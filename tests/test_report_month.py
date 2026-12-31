"""The monthly report: the month read week by week, its layout, its reasons, the page and the command.

Hand case, Monday to Friday, 8 h a day, Friday 3 April off, days lost negative. A (5 d) then B (10 d) then C (5 d).
Four updates:

- Friday 27 February 17:00: the plan. A 2 to 6 March, B 9 to 20, C 23 to 27.
- Monday 9 March: A is done on time. B, not started, is raised from 10 to 15 d: C ends 5 d later, 6 April.
- Monday 16 March: B started on 9 March, 12 d left where 10 were planned: 2 d lost, C ends 8 April.
- Monday 23 March: B has 7 d left, as planned.

So March loses 2 d by progress and 5 d by replanning. Compared end to end, B has started: its 5 days more would
read as progress.
"""

import json
import re
from dataclasses import replace

import pandas as pd
import pytest
from conftest import read_folder
from streamlit.testing.v1 import AppTest
from test_page_golden import APP
from test_report import built, labelled, ran, ticks
from xerkit import FM, MON_FRI_8H, SM, active, done, hours, snap, todo, xer_text

from xerscope.analysis import Baseline
from xerscope.analysis.updates.changelog import changelog, summary, weekly_change_counts, weekly_change_matrix
from xerscope.analysis.updates.delay_by_code import delay_by_code
from xerscope.analysis.updates.forensics import half_step
from xerscope.analysis.updates.longest_path import next_lowest_float, open_path
from xerscope.analysis.updates.progress import missed_commitments, past_late_dates
from xerscope.anonymize import Anonymizer
from xerscope.cli import main
from xerscope.report.figures import check_results
from xerscope.report.html import ROW_LIMIT, _table, render
from xerscope.report.layout import builtin_layout, dumps_layout, loads_layout
from xerscope.report.month import Span, change_names, gather_month, month_without_names, months, reasons_unplaced
from xerscope.report.month_sections import MONTH_CONTENTS, _performance_alerts, headline, summary_sentences
from xerscope.report.sections import Table, performance_alerts
from xerscope.store import SnapshotStore
from xerscope.viz.charts import INDEX_ALERT
from xerscope.xer import build_snapshot
from xerscope.xer.parser import parse_bytes

CODES = [("A", "Discipline", "CIVIL WORKS"), ("B", "Discipline", "ELECTRICAL"), ("C", "Discipline", "CIVIL WORKS")]
LINKS = [("A", "B", "FS", 0), ("B", "C", "FS", 0)]


def dates(start: str, end: str) -> dict[str, str]:
    """The dates P6 stores for open work, from ``start`` 08:00 to ``end`` 17:00 (month-day of 2026)."""
    first, last = f"2026-{start} 08:00", f"2026-{end} 17:00"
    return dict(early_start_date=first, early_end_date=last, restart_date=first, reend_date=last)


START_ON_FRIDAY_EVENING = dict.fromkeys(["early_start_date", "restart_date"], "2026-03-06 17:00")


def month_files(**work: str) -> dict[str, bytes]:
    """The four updates of the module's docstring; ``work``: labor unit columns given to every task, without
    which no update has an SPI."""
    pour, pull, test = (dict(task_name=name, **work) for name in ("Pour raft", "Pull cables", "Test panels"))
    poured = done("A", act_start_date="2026-03-02 08:00", act_end_date="2026-03-06 17:00", **pour)
    pulling = dict(act_start_date="2026-03-09 08:00", target_drtn_hr_cnt="120", **pull)
    updates = {
        "2026-02-27 17:00": [
            todo("A", **hours(40), **dates("03-02", "03-06"), **pour),
            # B starts at the close of Friday 6: committed for the week to Monday 9 at 08:00 (a start at that
            # status date would be the next week's), with no working time between the two instants
            todo("B", **hours(80), **dates("03-09", "03-20") | START_ON_FRIDAY_EVENING, **pull),
            todo("C", **hours(40), **dates("03-23", "03-27"), **test),
        ],
        "2026-03-09 08:00": [
            poured,
            todo("B", **hours(120), **dates("03-09", "03-27"), **pull),
            todo("C", **hours(40), **dates("03-30", "04-06"), **test),
        ],
        "2026-03-16 08:00": [
            poured,
            active("B", remain_drtn_hr_cnt="96", **pulling, **dates("03-16", "03-31")),
            todo("C", **hours(40), **dates("04-01", "04-08"), **test),
        ],
        "2026-03-23 08:00": [
            poured,
            active("B", remain_drtn_hr_cnt="56", **pulling, **dates("03-23", "03-31")),
            todo("C", **hours(40), **dates("04-01", "04-08"), **test),
        ],
    }
    return {
        f"KRAKEN_{date[:10]}.xer": xer_text(tasks, LINKS, codes=CODES, data_date=date).encode()
        for date, tasks in updates.items()
    }


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    out = tmp_path_factory.mktemp("month")
    for name, data in month_files().items():
        (out / name).write_bytes(data)
    return out


@pytest.fixture(scope="module")
def store(folder):
    return SnapshotStore.from_folder(folder)


def read(store, code_type="Discipline", baseline=True):
    span = months(store)[-1]
    against = Baseline.from_snapshot(store.first) if baseline else None
    results = check_results(store, against, span.start, span.end)
    return gather_month(store, results, lambda update: against, code_type, span)


@pytest.fixture(scope="module")
def figures(store):
    return read(store)


# --- the month ------------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_month_is_the_sum_of_its_weeks_and_not_its_two_ends(store, figures):
    """The hand count of the module's docstring; end to end the 5 days replanned read as progress."""
    assert figures.weeks["slip_wd"].tolist() == [0.0, -2.0, 0.0]
    assert figures.weeks["replanning_wd"].tolist() == [-5.0, 0.0, 0.0]
    assert figures.finish_shift_wd == -7.0
    assert summary_sentences(figures)[0].startswith(
        "The forecast finish is 08 Apr 2026: 7 working days lost this month"
    )
    assert "Progress accounts for -2.0 wd and replanning for -5.0 wd." in summary_sentences(figures)
    ends = half_step(store.first, store.latest)
    assert (ends.slip_wd, ends.replanning_wd) == (-7.0, 0.0)


@pytest.mark.oracle("property")
def test_a_calendar_changed_in_the_month_is_said_when_the_weeks_do_not_add_up_to_it(figures):
    """The last update takes Thursday 2 April off (46114) and C ends on the 9th.

    The month, on that calendar: 30, 31 March, 1, 6, 7, 8, 9 April, 7 d lost. The weeks, each on its own: 5 + 2 + 1.
    """
    files = month_files()
    name, last = list(files.items())[-1]
    day_off = MON_FRI_8H.replace("(0||0(d|46115)())", "(0||0(d|46114)())(0||1(d|46115)())")
    changed = last.decode().replace(MON_FRI_8H, day_off).replace("2026-04-08 17:00", "2026-04-09 17:00")
    files[name] = changed.encode()
    moved = read(SnapshotStore([build_snapshot(parse_bytes(data, source=name)) for name, data in files.items()]))
    assert (moved.finish_shift_wd, moved.weeks["finish_shift_wd"].sum()) == (-7.0, -8.0)
    alerts = " ".join(MONTH_CONTENTS["attention"](moved).tables[0].frame["alert_message"])
    assert "The weeks add up to -8.0 wd and the month to -7.0 wd" in alerts
    assert "add up to" not in " ".join(MONTH_CONTENTS["attention"](figures).tables[0].frame["alert_message"])


@pytest.mark.oracle("property")
def test_the_week_each_value_moved_the_finish(figures):
    table = figures.by_code.set_index("code_value")
    assert table.loc["ELECTRICAL", "Week to 16 Mar 2026 (wd)"] == -2.0
    assert table.loc["ELECTRICAL"].drop("Week to 16 Mar 2026 (wd)").fillna(0).eq(0).all()


@pytest.mark.oracle("property")
def test_a_month_opens_with_the_update_before_it_and_a_status_date_on_the_1st_closes_the_one_before():
    def spans(*days):
        made = [snap([todo("A", **hours(8))], data_date=f"2026-{day} 08:00") for day in days]
        named = [replace(snapshot, source=f"{day}.xer") for snapshot, day in zip(made, days, strict=True)]
        return [(str(span.month), span.start, span.end) for span in months(SnapshotStore(named))]

    assert spans("03-02", "03-30", "04-06", "04-27") == [("2026-03", 0, 1), ("2026-04", 1, 3)]
    assert spans("03-01", "04-01", "05-01") == [("2026-03", 0, 1), ("2026-04", 1, 2)]
    assert spans("03-15") == []


@pytest.mark.oracle("property")
def test_a_duration_raised_and_a_gap_between_updates_are_alerts(store, figures):
    alerts = MONTH_CONTENTS["attention"](figures).tables[0].frame
    assert alerts["alert_message"].str.contains("B Pull cables: remaining duration raised from 10 to 15 days").any()
    assert not alerts["alert_message"].str.contains("days without an update").any()
    two = read(SnapshotStore([store.first, store.latest]))
    assert "23 days without an update before 23 Mar 2026" in " ".join(
        MONTH_CONTENTS["attention"](two).tables[0].frame["alert_message"]
    )


@pytest.mark.oracle("property")
def test_the_demo_month_adds_up_to_the_move_of_its_finish(sample_dir):
    demo = read(SnapshotStore.from_folder(sample_dir), code_type=None)
    weeks = demo.weeks
    parts = weeks["slip_wd"] + weeks["replanning_wd"] + weeks["residual_wd"]
    assert parts.sum() == pytest.approx(demo.finish_shift_wd) and parts.tolist() == weeks["finish_shift_wd"].tolist()
    assert MONTH_CONTENTS["finish"](demo).tables[0].frame["finish_shift_wd"].iloc[-1] == demo.finish_shift_wd


@pytest.mark.oracle("property")
def test_a_month_without_baseline_or_code_says_so(store):
    page = render(builtin_layout("monthly"), read(store, code_type=None, baseline=False))
    assert "no baseline" in page and "no task code was picked" in page


@pytest.mark.oracle("property")
def test_the_ppc_of_the_month_counts_the_commitments_of_every_week(figures):
    """Week to 9 March: A to start and to finish, both kept, and B to start, not kept: 2 of 3. Week to 16 March:
    B to start, kept: 1 of 1. Week to 23 March: none. The month: 3 of 4, 75 %."""
    assert headline(figures)[2] == ("PPC of the month", "75 %", "3 of 4 commitments")


@pytest.mark.oracle("property")
def test_the_slip_no_task_explains_adds_up_the_weeks_whatever_its_sign(store, monkeypatch):
    """The three weeks leave +1, -2 and 0 wd of slip to no task: 3 wd in the month."""
    left_wd = iter([1.0, -2.0, 0.0])

    def with_a_part_of_no_task(old, new, code_type):
        read = delay_by_code(old, new, code_type)
        return replace(read, together_wd=read.slip_wd - next(left_wd))

    monkeypatch.setattr("xerscope.report.month.delay_by_code", with_a_part_of_no_task)
    assert read(store).unattributed_wd == 3.0


@pytest.mark.oracle("property")
def test_the_milestones_of_the_month_are_those_still_open():
    """M1 was due on Friday 6 March and is now due on Tuesday 10: 2 wd lost. M2 is finished and M4 deleted in the
    month: neither is open. M3 is new: no date at the start of the month, no move."""

    def milestone(code: str, day: str) -> dict:
        finish = f"2026-{day} 17:00"
        return todo(code, task_type="TT_FinMile", early_end_date=finish, reend_date=finish, **hours(0))

    finished = done("M2", task_type="TT_FinMile", act_end_date="2026-03-06 17:00")
    plan = [milestone(code, "03-06") for code in ("M1", "M2", "M4")]
    now = [milestone("M1", "03-10"), finished, milestone("M3", "03-12")]
    updates = [
        replace(snap(tasks, data_date=date), source=f"{date[:10]}.xer")
        for tasks, date in ((plan, "2026-02-27 17:00"), (now, "2026-03-09 08:00"))
    ]
    listed = read(SnapshotStore(updates), code_type=None).milestones.set_index("task_code")
    assert listed.index.tolist() == ["M1", "M3"]
    assert listed.loc["M1", ["bl_finish", "month_start", "latest_forecast"]].dt.day.tolist() == [6, 6, 10]
    assert listed.loc["M1", ["month_wd", "baseline_wd"]].tolist() == [-2.0, -2.0]
    assert listed.loc["M3", ["bl_finish", "month_start", "month_wd", "baseline_wd"]].isna().all()


# --- the analyses it adds -------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_a_commitment_missed_two_weeks_running_counts_twice():
    """B was to start on Tuesday 3 March; it has not on the 9th, nor on the 16th, announced for the 10th."""
    plans = [("2026-03-02 08:00", "03-03"), ("2026-03-09 08:00", "03-10"), ("2026-03-16 08:00", "03-17")]
    updates = [
        replace(snap([todo("B", **hours(80), **dates(day, "03-31"))], data_date=date), source=f"{day}.xer")
        for date, day in plans
    ]
    missed = missed_commitments(SnapshotStore(updates))
    assert missed[["task_code", "commitment", "times_missed"]].values.tolist() == [["B", "Start", 2]]
    assert (missed["first_planned"][0].day, missed["forecast_now"][0].day) == (3, 17)


@pytest.mark.oracle("property")
def test_a_series_of_one_update_has_no_missed_commitment():
    """A commitment is missed between two updates: one update alone holds none."""
    update = snap([todo("B", **hours(80), **dates("03-03", "03-31"))])
    missed = missed_commitments(SnapshotStore([update]))
    assert missed.empty
    assert list(missed.columns) == [
        "task_code", "task_name", "commitment", "times_missed", "first_planned", "forecast_now",
    ]  # fmt: skip


@pytest.mark.oracle("property")
def test_only_open_work_past_its_late_date_is_late():
    """Late dates: B 6 March, passed on the 9th; D 9 March 08:00, the status date itself; E 10 March, not passed."""
    late = {"B": "2026-03-06 08:00", "D": "2026-03-09 08:00", "E": "2026-03-10 08:00"}
    plan = [
        todo(code, **hours(8), **dates("03-04", "03-04"), late_start_date=day, late_end_date="2026-03-31 17:00")
        for code, day in late.items()
    ]
    now = [todo(code, **hours(8), **dates("03-11", "03-11")) for code in late]
    found = past_late_dates(snap(plan), snap(now, data_date="2026-03-09 08:00"))
    assert found[["task_code", "due"]].values.tolist() == [["B", "Start"], ["D", "Start"]]
    begun = [active(code, act_start_date="2026-03-09 08:00", **dates("03-09", "03-11")) for code in late]
    assert past_late_dates(snap(plan), snap(begun, data_date="2026-03-09 08:00")).empty


@pytest.mark.oracle("property")
def test_an_open_milestone_past_its_late_date_is_late_once_on_the_end_it_has():
    """Both late dates of each milestone are 6 March, before the status date of the 9th."""
    late = dict(late_start_date="2026-03-06 17:00", late_end_date="2026-03-06 17:00")
    plan = [todo("END", **FM, **late, **dates("03-11", "03-11")), todo("GO", **SM, **late, **dates("03-11", "03-11"))]
    now = [todo("END", **FM, **dates("03-11", "03-11")), todo("GO", **SM, **dates("03-11", "03-11"))]
    found = past_late_dates(snap(plan, data_date="2026-03-02 08:00"), snap(now, data_date="2026-03-09 08:00"))
    assert found[["task_code", "due"]].values.tolist() == [["END", "Finish"], ["GO", "Start"]]


@pytest.mark.oracle("property")
def test_the_path_and_the_next_lowest_float_share_no_task(sample_dir):
    latest = SnapshotStore.from_folder(sample_dir).latest
    on_path, following = open_path(latest), next_lowest_float(latest, 6)
    assert len(following) == 6 and not set(on_path["task_code"]) & set(following["task_code"])
    assert following["total_float_d"].is_monotonic_increasing
    left_out = latest.by_code.drop([*on_path["task_code"], *following["task_code"]])
    open_left = left_out[~left_out["is_complete"].astype(bool) & ~left_out["is_loe"].astype(bool)]
    assert open_left["total_float_d"].min() >= following["total_float_d"].max()


@pytest.mark.oracle("property")
def test_no_late_date_has_passed_when_the_newer_update_has_no_data_date():
    """A late date passes by a status date: without one in the newer update, none has."""
    plan = [todo("B", **hours(8), late_start_date="2026-03-06 08:00", late_end_date="2026-03-06 17:00")]
    newer = snap([todo("B", **hours(8))], project={"last_recalc_date": "", "plan_start_date": ""})
    assert newer.data_date is None
    found = past_late_dates(snap(plan), newer)
    assert found.empty
    assert list(found.columns) == ["task_code", "task_name", "due", "late_date", "forecast_now"]


# --- the reasons ----------------------------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_every_change_of_the_plan_is_listed_and_named_without_naming_a_task(figures):
    names = change_names(figures.changes)
    assert len(set(names)) == len(figures.changes) > 0
    assert any(re.fullmatch(r"2026-03-09 \d/\d #[0-9a-f]{4} remaining duration increased", name) for name in names)
    assert set(figures.changes["category"]) == {"Durations"}  # no progress, date or float: nobody typed them


@pytest.mark.oracle("property")
def test_a_reason_is_printed_beside_its_change_and_saved_with_the_draft(figures):
    name = change_names(figures.changes)[0]
    layout = builtin_layout("monthly").with_reasons({name: 'Longer <cable> "route"'})
    assert "Longer &lt;cable&gt;" in render(layout, figures)
    assert loads_layout(dumps_layout(layout)) == layout and layout.own_words == ['Longer <cable> "route"']
    assert layout.without_texts().reasons == () and layout.with_reasons({name: " "}).reasons == ()
    assert builtin_layout("monthly_delay").keeping_texts_of(layout).reasons == layout.reasons


@pytest.mark.oracle("property")
def test_a_reason_given_is_printed_however_long_the_table():
    names = tuple(f"change {number}" for number in range(ROW_LIMIT + 5))
    table = Table("t", pd.DataFrame({"task_code": names}), "none", change_names=names)
    layout = builtin_layout("monthly").with_reasons({names[-1]: "The last one"})
    assert "The last one" in _table(table, layout)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("text", "said"),
    [
        ('period = "year"\n[[section]]\nkind = "finish"', "period must be one of week, month"),
        ('[[section]]\nkind = "progress"', "section 1: kind must be one of"),
        ('period = "month"\n[[section]]\nkind = "finish"\n[[reason]]\nchange = 3', "reason 1: change must be a text"),
        ('period = "month"\nreason = 1\n[[section]]\nkind = "finish"\n', None),
    ],
)
def test_a_wrong_monthly_layout_is_refused_with_its_place(text, said):
    if said is None:  # "reason" inside [report] is not the table of reasons
        assert loads_layout(f"[report]\n{text}").reasons == ()
        return
    with pytest.raises(ValueError, match=said):
        loads_layout(f"[report]\n{text}", "mine.toml")


# --- the file, the command, the page --------------------------------------------------------------------


@pytest.mark.oracle("property")
def test_the_anonymized_month_holds_no_name_of_the_files(figures):
    raws = (parse_bytes(data, source=name) for name, data in month_files().items())
    anonymous = Anonymizer.from_raws(raws, key=b"k" * 32)
    layout = builtin_layout("monthly")
    named, page = render(layout, figures), render(layout, month_without_names(figures, anonymous.frame))
    for name in ("Pull cables", "ELECTRICAL", "KRAKEN", "Discipline"):
        assert name in named and name not in page, name
    # a value has the code the downloads of the session give it
    value = anonymous.frame(pd.DataFrame({"code_value": ["ELECTRICAL"]}))["code_value"].iloc[0]
    assert value.startswith("XV") and value in page and "remaining duration increased" in page


@pytest.mark.oracle("property")
def test_a_value_that_can_name_something_is_hidden(figures):
    named = figures.changes.assign(category="Calendars", field="Crew K", before="Crew K", after="")
    hidden = month_without_names(replace(figures, changes=named), lambda frame: frame).changes
    assert (set(hidden["before"]), set(hidden["after"]), set(hidden["field"])) == ({"[hidden]"}, {""}, {""})


@pytest.mark.oracle("property")
def test_the_command_writes_the_month_asked_for(folder, tmp_path, capsys):
    out = tmp_path / "m.html"
    assert main(["report", str(folder), "--layout", "monthly", "--month", "2026-03", "--out", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    assert "March 2026" in page and headline(read(SnapshotStore.from_folder(folder)))[0][1] in page
    for wrong, said in (
        (["--layout", "monthly", "--month", "2026-07"], "the folder gives: 2026-03"),
        (["--month", "2026-03"], "--month needs a monthly layout"),
    ):
        with pytest.raises(SystemExit):
            main(["report", str(folder), *wrong, "--out", str(out)])
        assert said in capsys.readouterr().err


@pytest.fixture
def page(folder, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    monkeypatch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    app = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    ran(app.switch_page("views/report.py"))
    return ran(app.radio(key="report_period").set_value("month"))


@pytest.mark.oracle("property")
def test_the_month_is_built_from_the_sections_chosen(page):
    ran(page.sidebar.toggle(key="anon_exports").set_value(False))
    ran(labelled(page.checkbox, "Progress").uncheck())
    ran(page.selectbox(key="report_code_type").set_value("Discipline"))
    text = built(page).data.decode()
    assert "March 2026" in text and "<h2>Progress</h2>" not in text and "<h2>Changes to explain</h2>" in text
    assert "ELECTRICAL" in text


@pytest.mark.oracle("property")
def test_the_week_and_the_month_each_keep_their_draft(page):
    page.text_area[0].set_value("About March")
    ran(page.radio(key="report_period").set_value("week"))  # typed and changed in one go
    assert page.text_area[0].value == "" and "Next two weeks" in ticks(page)
    ran(page.text_area[0].set_value("About the week"))
    ran(page.switch_page("views/ppc.py"))
    ran(page.switch_page("views/report.py"))
    assert page.radio(key="report_period").value == "week" and page.text_area[0].value == "About the week"
    ran(page.radio(key="report_period").set_value("month"))
    assert page.text_area[0].value == "About March" and "Next month" in ticks(page)


@pytest.mark.oracle("property")
def test_a_reason_typed_reaches_the_report_and_survives_a_move(page):
    ran(page.sidebar.toggle(key="anon_exports").set_value(False))
    field = next(box for box in page.text_input if "remaining duration increased, 10 to 15" in box.label)
    field.set_value("The fabricator asked for it")
    ran(labelled(page.button, "Down").click())  # typed and moved in one go
    assert "The fabricator asked for it" in [box.value for box in page.text_input]
    assert "The fabricator asked for it" in built(page).data.decode()


@pytest.mark.oracle("property")
def test_a_long_list_of_changes_is_shown_by_parts_and_loses_no_reason(tmp_path, monkeypatch):
    """23 tasks each raised from 1 to 2 days: 20 fields, then 3; a reason typed in the first part is kept."""
    codes = [f"T{number:02}" for number in range(23)]
    for date, work in (("2026-03-02 08:00", 8), ("2026-03-09 08:00", 16)):
        tasks = [todo(code, **hours(work), **dates("03-16", "03-17")) for code in codes]
        (tmp_path / f"KRAKEN_{date[:10]}.xer").write_bytes(xer_text(tasks, data_date=date).encode())
    monkeypatch.setenv("XERSCOPE_DATA", str(tmp_path))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    monkeypatch.delenv("XERSCOPE_DATA_LOCKED", raising=False)
    app = read_folder(AppTest.from_file(APP, default_timeout=120).run())
    ran(app.switch_page("views/report.py"))
    ran(app.radio(key="report_period").set_value("month"))
    total = len(read(SnapshotStore.from_folder(tmp_path), code_type=None).changes)

    def fields():
        return [box for box in app.text_input if box.placeholder == "Why was it changed?"]

    parts = next(box for box in app.selectbox if box.label == f"Changes shown, of {total}")
    assert len(fields()) == 20 and total > 20
    fields()[0].set_value("Agreed on site")
    ran(parts.set_value(parts.options[-1]))  # typed and turned in one go
    assert len(fields()) == total - 20 * (len(parts.options) - 1)
    ran(app.sidebar.toggle(key="anon_exports").set_value(False))
    assert "Agreed on site" in built(app).data.decode()


# --- a file replaced after its reasons were written -----------------------------------------------------


def files_with_c_raised() -> dict[str, bytes]:
    """The month's first two updates, the second one replaced: C is raised from 5 to 10 days, B is not."""
    first, second = list(month_files().items())[:2]
    tasks = [
        done("A", act_start_date="2026-03-02 08:00", act_end_date="2026-03-06 17:00", task_name="Pour raft"),
        todo("B", **hours(80), **dates("03-09", "03-20"), task_name="Pull cables"),
        todo("C", **hours(80), **dates("03-23", "04-06"), task_name="Test panels"),
    ]
    replaced = xer_text(tasks, LINKS, codes=CODES, data_date="2026-03-09 08:00").encode()
    return dict([first, (second[0], replaced)])


def two_updates(files: dict[str, bytes]):
    store = SnapshotStore([build_snapshot(parse_bytes(data, source=name)) for name, data in files.items()])
    return read(store, code_type=None)


@pytest.mark.oracle("property")
def test_a_reason_is_not_printed_beside_the_change_of_a_replaced_file():
    """B raised, then C raised in its place: as many changes, of the same kinds, at the same places."""
    before = two_updates(dict(list(month_files().items())[:2]))
    after = two_updates(files_with_c_raised())
    assert before.changes["change"].tolist() == after.changes["change"].tolist()
    assert (set(before.changes["task_code"]), set(after.changes["task_code"])) == ({"A", "B"}, {"A", "C"})
    layout = builtin_layout("monthly").with_reasons(dict.fromkeys(before.changes["name"], "Longer cable route"))
    assert "Longer cable route" in render(layout, before) and reasons_unplaced(before, layout.reasons) == []
    assert "Longer cable route" not in render(layout, after)
    assert reasons_unplaced(after, layout.reasons) == list(layout.reasons)


@pytest.mark.oracle("property")
def test_the_same_files_give_the_same_names_and_the_anonymized_month_keeps_them(figures):
    assert two_updates(month_files()).changes["name"].tolist() == figures.changes["name"].tolist()
    anonymous = Anonymizer.from_raws([parse_bytes(data, source=name) for name, data in month_files().items()])
    layout = builtin_layout("monthly").with_reasons({figures.changes["name"][0]: "Agreed on site"})
    assert "Agreed on site" in render(layout, month_without_names(figures, anonymous.frame))


@pytest.mark.oracle("property")
def test_only_the_reasons_of_the_month_shown_are_unplaced(figures):
    """A name saved before the week's mark existed, one no date can be read in, and one of another month."""
    old = ("2026-03-09 1/2 remaining duration increased", "Old draft")
    unreadable, other = ("by hand", "Typed"), ("2026-02-09 1/1 #0000 lag changed", "February")
    assert reasons_unplaced(figures, (old, unreadable, other)) == [old, unreadable]


@pytest.mark.oracle("property")
def test_the_page_keeps_the_reasons_of_a_replaced_file_until_they_are_emptied(page):
    old = "2026-03-09 1/2 remaining duration increased"
    page.session_state["report_draft"] = {"month": builtin_layout("monthly").with_reasons({old: "Old Pull cables"})}
    ran(page.run())

    def unplaced():
        return [box for box in page.text_input if box.placeholder == "Emptied: deleted"]

    assert [box.value for box in unplaced()] == ["Old Pull cables"]
    ran(page.button(key="report_build").click())
    refused = " ".join(shown.value for shown in [*page.error, *page.warning])
    assert "hold a name" in refused  # Anonymous exports is on: a reason kept is checked too
    ran(page.sidebar.toggle(key="anon_exports").set_value(False))
    assert "Old Pull cables" not in built(page).data.decode()
    ran(unplaced()[0].set_value(""))
    assert unplaced() == [] and page.session_state["report_draft"]["month"].reasons == ()


@pytest.mark.oracle("property")
def test_the_command_says_how_many_reasons_it_left_out(folder, tmp_path, capsys):
    draft = tmp_path / "draft.toml"
    old = {"2026-03-09 1/2 remaining duration increased": "Old draft"}
    draft.write_text(dumps_layout(builtin_layout("monthly").with_reasons(old)), encoding="utf-8")
    out = tmp_path / "m.html"
    assert main(["report", str(folder), "--layout", str(draft), "--out", str(out)]) == 0
    assert "1 reason not printed" in capsys.readouterr().err and "Old draft" not in out.read_text(encoding="utf-8")


def measured_month(folder_of_files, files: dict[str, bytes], kinds: list[str]):
    """The month of ``files``, its four updates measured on the first one's plan, each under its own kind."""
    for name, data in files.items():
        (folder_of_files / name).write_bytes(data)
    store = SnapshotStore.from_folder(folder_of_files)
    span, against = months(store)[-1], Baseline.from_snapshot(store.first)
    chosen = {update.source: replace(against, kind=kind) for update, kind in zip(store, kinds, strict=True)}
    results = check_results(store, chosen[store.latest.source], span.start, span.end)
    return gather_month(store, results, lambda update: chosen[update.source], None, span)


@pytest.mark.oracle("property")
def test_the_month_says_what_its_spi_is_measured_against(tmp_path):
    """The latest update on a probable baseline, those of 27 February and 9 March on the fallback (ADR-0019:
    probable kinds are marked in every download). Both are said; of the earlier ones only 9 March: nothing is
    planned on 27 February, so no SPI of that date is printed. The anonymised month keeps the words and no name."""
    files = month_files(target_work_qty="40", remain_work_qty="40")
    figures = measured_month(tmp_path, files, ["fallback", "fallback", "exact", "probable"])
    anonymous = Anonymizer.from_raws((parse_bytes(data, source=name) for name, data in files.items()), key=b"k" * 32)
    hidden = month_without_names(figures, anonymous.frame)
    named_page, hidden_page = (render(builtin_layout("monthly"), each) for each in (figures, hidden))
    label = "BL 2026-02-27 · KRAKEN_2026-02-27.xer"
    assert f"baseline: {label} (an uncertain baseline)" in named_page
    assert "baseline: an uncertain baseline" in hidden_page and label not in hidden_page
    for page in (named_page, hidden_page):
        assert "SPI of earlier updates: the fallback (09 Mar 2026)" in page


@pytest.mark.oracle("property")
def test_a_month_without_labor_units_says_why_and_nothing_of_earlier_spi(tmp_path):
    """No update has an SPI: the card gives the cause, the baseline being there, and no earlier SPI is named."""
    figures = measured_month(tmp_path, month_files(), ["fallback"] * 4)
    page = render(builtin_layout("monthly"), figures)
    assert "<span>SPI (labor units)</span><b>–</b><span>no labor units planned to date</span>" in page
    assert "SPI of earlier updates" not in page


@pytest.mark.oracle("property")
def test_a_month_without_baseline_says_so_under_its_spi(store):
    page = render(builtin_layout("monthly"), read(store, baseline=False))
    assert "<span>SPI (labor units)</span><b>–</b><span>no baseline</span>" in page


# --- two updates of one day ------------------------------------------------------------------------------


def two_updates_one_day() -> dict[str, bytes]:
    """The first three updates, then one at 17:00 on the day of the third: B has 56 h left, so 5 days of work are
    done in the one working day passed and C ends Wed 1 April instead of Wed 8 April: 4 working days gained
    (2, 6, 7 and 8 April; 3 April is off)."""
    pulling = dict(act_start_date="2026-03-09 08:00", target_drtn_hr_cnt="120", task_name="Pull cables")
    evening = [
        done("A", act_start_date="2026-03-02 08:00", act_end_date="2026-03-06 17:00", task_name="Pour raft"),
        active("B", remain_drtn_hr_cnt="56", **pulling, **dates("03-17", "03-25")),
        todo("C", **hours(40), **dates("03-26", "04-01"), task_name="Test panels"),
    ]
    files = dict(list(month_files().items())[:3])
    files["KRAKEN_evening.xer"] = xer_text(evening, LINKS, codes=CODES, data_date="2026-03-16 17:00").encode()
    return files


@pytest.fixture(scope="module")
def one_day_folder(tmp_path_factory):
    out = tmp_path_factory.mktemp("one_day")
    for name, data in two_updates_one_day().items():
        (out / name).write_bytes(data)
    return out


@pytest.mark.oracle("standard")
def test_two_updates_of_one_day_are_two_weeks_in_the_table_by_code(one_day_folder):
    """The slip of each week as this file's docstring counts it: -2 wd by 08:00, +4 wd by 17:00."""
    table = read(SnapshotStore.from_folder(one_day_folder)).by_code.set_index("code_value")
    assert table.loc["ELECTRICAL", "Week to 16 Mar 2026 08:00 (wd)"] == -2.0
    assert table.loc["ELECTRICAL", "Week to 16 Mar 2026 17:00 (wd)"] == 4.0
    assert "Week to 09 Mar 2026 (wd)" in table.columns


@pytest.mark.oracle("property")
def test_two_updates_of_one_day_are_two_columns_of_the_changes_by_week(one_day_folder):
    store = SnapshotStore.from_folder(one_day_folder)
    weekly = weekly_change_counts(store)
    matrix = weekly_change_matrix(weekly)
    assert list(matrix.columns[2:]) == ["2026-03-09", "2026-03-16 08:00", "2026-03-16 17:00"]
    pairs = [summary(changelog(store[i - 1], store[i]))["count"].sum() for i in range(1, len(store))]
    assert matrix.iloc[:, 2:].sum().tolist() == pairs


@pytest.mark.oracle("property")
def test_the_pages_show_two_updates_of_one_day(one_day_folder, monkeypatch):
    monkeypatch.setenv("XERSCOPE_DATA", str(one_day_folder))
    monkeypatch.delenv("XERSCOPE_BASELINE", raising=False)
    app = read_folder(AppTest.from_file(APP, default_timeout=60).run())
    ran(app.switch_page("views/health.py"))
    ran(labelled(app.button, "Compute the trend on the 4 updates").click())
    columns = ["id", "check", "2026-02-27", "2026-03-09", "2026-03-16 08:00", "2026-03-16 17:00"]
    assert columns in [list(frame.value.columns) for frame in app.dataframe]
    ran(app.switch_page("views/ppc.py"))
    weeks = [json.loads(chart.proto.spec)["data"][0]["x"] for chart in app.get("plotly_chart")]
    assert ["2026-03-09", "2026-03-16 08:00", "2026-03-16 17:00"] in weeks


@pytest.mark.oracle("standard")
def test_the_sentences_of_both_reports_print_a_number_on_the_side_of_their_threshold(figures):
    """SPI is alerted under 0.95 and PPC under 80 %: 0.9496 is not written 0.95, nor 199 of 250 = 79.6 % as 80 %.
    Far from the threshold the texts keep their decimals."""
    assert performance_alerts(pd.Series([79.6]), 0.9496) == [
        ("Commitments", "PPC is 79.6 %, under the 80 % target; 1 of the 1 periods read are below it."),
        ("Earned value", "SPI is 0.9496: less work earned than planned to date."),
    ]
    far = [text for _, text in performance_alerts(pd.Series([50.0]), 0.68)]
    assert far[0].startswith("PPC is 50 %,") and far[1] == "SPI is 0.68: less work earned than planned to date."
    week = figures.ppc.iloc[:1].assign(kept=199, committed=250)
    progress = figures.progress.assign(spi=0.9496)
    month = replace(figures, ppc=week, progress=progress)
    alerts = dict(_performance_alerts(month)[::-1])
    assert "(PPC 79.6 %, target 80 %)" in alerts["Commitments"]
    assert alerts["Earned value"].startswith("SPI is 0.9496, ")


@pytest.mark.oracle("property")
@pytest.mark.parametrize(("reasons", "left"), [(0, 80), (ROW_LIMIT, 80), (ROW_LIMIT + 1, 79), (120, 0)])
def test_every_change_with_a_reason_is_printed_and_the_rest_is_counted(reasons, left):
    """120 changes: the table prints 40 rows, and more only when more than 40 carry the planner's reason."""
    names = tuple(f"change {number}" for number in range(120))
    table = Table("t", pd.DataFrame({"task_code": names}), "none", change_names=names)
    given = {name: f"Reason of {name}." for name in names[120 - reasons :]}  # the last ones of the table
    text = _table(table, builtin_layout("monthly").with_reasons(given))
    assert text.count("Reason of ") == reasons and text.count("<tr>") - 1 == 120 - left
    assert (f"{left} more rows are in xerscope" in text) == bool(left)


@pytest.mark.oracle("property")
@pytest.mark.parametrize(
    ("without", "start"), [((), 1.0), ((1,), None), ((1, 2), None)], ids=["all", "not the opening", "the last only"]
)
def test_the_spi_at_the_start_of_a_month_is_that_of_its_opening_update_or_none(tmp_path, without, start):
    """The weeks from 9 to 23 March. At 9 March A alone is planned and it is done: SPI 40 / 40 = 1.00. An
    opening update without a baseline has no SPI, and a later update's is not written in its place."""
    for name, data in month_files(target_work_qty="40", remain_work_qty="40").items():
        (tmp_path / name).write_bytes(data)
    store = SnapshotStore.from_folder(tmp_path)
    span, against = Span(months(store)[-1].month, 1, 3), Baseline.from_snapshot(store.first)
    chosen = {update.source: None if index in without else against for index, update in enumerate(store)}
    results = check_results(store, against, span.start, span.end)
    figures = gather_month(store, results, lambda update: chosen[update.source], None, span)
    page = render(builtin_layout("monthly"), figures)
    first, last = figures.spi
    assert first == start and last is not None and last < INDEX_ALERT
    assert f"<b>{last:.2f}</b><span>{'–' if start is None else '1.00'} before</span>" in page
    said = "" if start is None else ", 1.00 at the start of the month"
    assert f"SPI is {last:.2f}{said}: less work earned than planned." in page
