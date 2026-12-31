"""The "Needs attention" rows of both reports: one row per alert of docs/report.md, "Rules it applies", raised and not.

The figures are those of the hand cases of ``test_report`` (a week) and ``test_report_month`` (a month) with
a quality table where no criterion began to fail, so that each alert left is counted by hand in those files.
A case changes one figure and gives the whole list that must follow. The limits are those of docs/report.md:
a float under 0 (a move under 0.005 wd is a rounding), PPC under 80 %, SPI under 0.95, more than 10 calendar
days between two updates, a remaining duration raised by 5 days or more, a commitment missed more than once.
"""

from __future__ import annotations

from dataclasses import replace

import pandas as pd
import pytest
from test_report import figures, folder  # noqa: F401  (the hand case of the week, as fixtures)
from test_report_month import month_files, read

from xerscope.report import html, month_sections, sections
from xerscope.report.month_sections import MONTH_CONTENTS
from xerscope.report.sections import CONTENTS
from xerscope.store import SnapshotStore
from xerscope.xer import build_snapshot
from xerscope.xer.parser import parse_bytes

pytestmark = pytest.mark.oracle("property")

NO_QUALITY = pd.DataFrame({"standard": ["DCMA 14-Point"], "newly_failing": [""]})  # nothing began to fail
NEWLY_FAILING = pd.DataFrame({"standard": ["DCMA 14-Point"], "newly_failing": ["DCMA-07 Negative Float"]})
QUALITY_ALERT = ("Schedule quality", "DCMA 14-Point: now failing DCMA-07 Negative Float.")

# A done on time, B raised by 5 days (C 5 days later), then 2 days lost by progress: 3 of 4 commitments kept
FINISH = ("Finish", "Progress alone moved the finish: 2 working days lost.")
REPLANNED = ("Replanning", "Changes to the plan moved the finish: 5 working days lost.")
RAISED = ("Replanning", "B Pull cables: remaining duration raised from 10 to 15 days in the week to 09 Mar 2026.")
COMMITMENTS = ("Commitments", "3 of the 4 commitments of the month were kept (PPC 75 %, target 80 %).")
MONTH = [FINISH, REPLANNED, RAISED, COMMITMENTS]

# M, then E, 4 days lost by progress: 1 of 3 commitments kept
WEEK_FINISH = ("Finish", "Progress alone moved the finish: 4 working days lost.")
WEEK_PPC = ("Commitments", "PPC is 33 %, under the 80 % target; 1 of the 1 periods read are below it.")
WEEK = [WEEK_FINISH, WEEK_PPC]


def alerts(contents: dict, report) -> list[tuple[str, str]]:
    return [tuple(row) for row in contents["attention"](report).tables[0].frame.to_numpy().tolist()]


def without(base: list, *gone: tuple) -> list:
    return [alert for alert in base if alert not in gone]


@pytest.fixture(scope="module")
def month():
    snapshots = [build_snapshot(parse_bytes(data, source=name)) for name, data in month_files().items()]
    return replace(read(SnapshotStore(snapshots)), quality=NO_QUALITY)


@pytest.fixture(scope="module")
def week(figures):  # noqa: F811
    return replace(figures, quality=NO_QUALITY)


# --- the month ------------------------------------------------------------------------------------------


def weeks_with(month, column: str, *values) -> dict:
    return {"weeks": month.weeks.assign(**{column: list(values)})}


def changes_with(month, **row) -> dict:
    """One change more, of task A in the week to 9 March."""
    added = {"data_date": month.weeks["data_date"][0], "task_code": "A", "task_name": "Pour raft", **row}
    return {"changes": pd.concat([month.changes, pd.DataFrame([added])], ignore_index=True)}


def commitments(month, kept: int, committed: int) -> dict:
    return {"ppc": month.ppc.iloc[:1].assign(kept=kept, committed=committed)}


def spi_at_the_ends(month, first: float, last: float) -> dict:
    progress = pd.DataFrame({"data_date": [month.start_date, month.data_date], "spi": [first, last]})
    return {"progress": progress}


def missed(month, times: int) -> dict:
    return {"missed": month.missed.assign(times_missed=times)}


REWRITTEN = (
    "Record",
    "Actual dates already reported were changed or removed, by task: A (1). Keep the reason on file.",
)
LATE = ("Late dates", "2 starts or finishes passed the latest date the plan of the month could bear.")


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        pytest.param(lambda m: {}, MONTH, id="as counted"),
        pytest.param(lambda m: weeks_with(m, "slip_wd", 0, -0.004, 0), without(MONTH, FINISH), id="no slip"),
        pytest.param(
            lambda m: weeks_with(m, "replanning_wd", -0.004, 0, 0), without(MONTH, REPLANNED), id="not replanned"
        ),
        pytest.param(
            lambda m: weeks_with(m, "replanning_wd", 1, 0, 0),
            [
                FINISH,
                ("Replanning", "Part of the slip was absorbed by replanning: check the new plan can be held."),
                RAISED,
                COMMITMENTS,
            ],
            id="slip absorbed",
        ),
        pytest.param(
            lambda m: changes_with(m, change="remaining duration increased", delta=4, before="5", after="9"),
            MONTH,
            id="raised 4 days",
        ),
        pytest.param(
            lambda m: weeks_with(m, "longest_path_float_d", 0, 0, -0.1),
            [
                *MONTH[:3],
                ("Float", "The longest path has -0.1 working days of float: a date set in the schedule is missed."),
                COMMITMENTS,
            ],
            id="negative float",
        ),
        pytest.param(lambda m: weeks_with(m, "longest_path_float_d", 0, 0, -0.004), MONTH, id="float of a rounding"),
        pytest.param(
            lambda m: changes_with(m, change="actual start changed (retroactive)"),
            [*MONTH[:3], REWRITTEN, COMMITMENTS],
            id="actual date rewritten",
        ),
        pytest.param(
            lambda m: {"late": pd.DataFrame({"task_code": ["B", "C"]})},
            [*MONTH[:3], LATE, COMMITMENTS],
            id="late dates",
        ),
        pytest.param(lambda m: commitments(m, 4, 5), without(MONTH, COMMITMENTS), id="PPC 80"),
        pytest.param(
            lambda m: commitments(m, 799, 1000),
            [
                *MONTH[:3],
                ("Commitments", "799 of the 1000 commitments of the month were kept (PPC 79.9 %, target 80 %)."),
            ],
            id="PPC 79.9",
        ),
        pytest.param(lambda m: missed(m, 1), MONTH, id="missed once"),
        pytest.param(
            lambda m: missed(m, 2), [*MONTH, ("Commitments", "Missed more than once: B (2).")], id="missed twice"
        ),
        pytest.param(lambda m: spi_at_the_ends(m, 1.0, 0.95), MONTH, id="SPI 0.95"),
        pytest.param(
            lambda m: spi_at_the_ends(m, 1.0, 0.949),
            [*MONTH, ("Earned value", "SPI is 0.949, 1.00 at the start of the month: less work earned than planned.")],
            id="SPI 0.949",
        ),
        pytest.param(lambda m: {"quality": NEWLY_FAILING}, [*MONTH, QUALITY_ALERT], id="a criterion begins to fail"),
        # the first update dated so many calendar days before that of 9 March
        pytest.param(lambda m: {"start_date": pd.Timestamp("2026-02-27 08:00")}, MONTH, id="10 days apart"),
        pytest.param(
            lambda m: {"start_date": pd.Timestamp("2026-02-26 08:00")},
            [
                *MONTH,
                (
                    "Reading",
                    "11 days without an update before 09 Mar 2026: a change of plan can read as slow "
                    "progress. Load the weekly updates.",
                ),
            ],
            id="11 days apart",
        ),
        pytest.param(
            lambda m: weeks_with(m, "note", "", "not recalculated: a loop", ""),
            [*MONTH, ("Reading", "The week to 16 Mar 2026 is not recalculated: a loop.")],
            id="week not read",
        ),
        pytest.param(
            lambda m: weeks_with(m, "engine_gap_wd", 0, -1, 0),
            [
                *MONTH,
                ("Reading", "The recalculated finish of a week differs from P6's: read the shifts as indications."),
            ],
            id="finish differs from P6",
        ),
        pytest.param(
            lambda m: weeks_with(m, "residual_wd", 0, 0.5, 0),
            [*MONTH, ("Reading", "+0.5 wd of the move are explained by no listed change.")],
            id="move not explained",
        ),
        pytest.param(
            lambda m: {"unattributed_wd": 0.5},
            [*MONTH, ("Reading", "0.5 wd of the slip come from no task.")],
            id="slip from no task",
        ),
    ],
)
def test_the_alerts_of_a_month(month, change, expected):
    assert alerts(MONTH_CONTENTS, replace(month, **change(month))) == expected


# --- the week -------------------------------------------------------------------------------------------


def shifted(week, **shifts_wd) -> dict:
    """The half-step with the shift of the steps named replaced."""
    steps = week.read.steps.set_index("step")
    for step, shift_wd in shifts_wd.items():
        steps.loc[step, "shift_wd"] = shift_wd
    return {"read": replace(week.read, steps=steps.reset_index())}


def read_with(week, **fields) -> dict:
    return {"read": replace(week.read, **fields)}


def ppc_of_the_week(week, share: float) -> dict:
    return {"ppc": week.ppc.assign(ppc_week=share)}


DIFFERS = ("Reading", "The recalculated finish differs from P6's: read the shifts as indications.")


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        pytest.param(lambda w: {}, WEEK, id="as counted"),
        pytest.param(lambda w: shifted(w, progress=-0.004), [WEEK_PPC], id="no slip"),
        pytest.param(lambda w: shifted(w, scope=0.004), WEEK, id="nothing won back"),
        pytest.param(
            lambda w: shifted(w, scope=1.0),
            [
                WEEK_FINISH,
                ("Replanning", "Part of the slip was absorbed by replanning: check the new plan can be held."),
                WEEK_PPC,
            ],
            id="slip absorbed",
        ),
        pytest.param(
            lambda w: {"read": None, "unread": "a loop"},
            [("Reading", "The updates cannot be recalculated: a loop."), WEEK_PPC],
            id="cannot be recalculated",
        ),
        pytest.param(lambda w: read_with(w, new_engine_gap_wd=1.0), [WEEK_FINISH, DIFFERS, WEEK_PPC], id="differs"),
        pytest.param(
            lambda w: read_with(w, residual_wd=-0.5),
            [WEEK_FINISH, ("Reading", "-0.5 wd of the move are explained by no listed change."), WEEK_PPC],
            id="move not explained",
        ),
        pytest.param(
            lambda w: {"by_code": replace(w.by_code, together_wd=-3.5)},
            [WEEK_FINISH, ("Reading", "-0.5 wd of the slip come from no task."), WEEK_PPC],
            id="slip from no task",
        ),
        pytest.param(
            lambda w: {"path_float_d": -0.1},
            [
                WEEK_FINISH,
                (
                    "Float",
                    "The longest path has -0.1 working days of float: a date set in the schedule is missed by "
                    "that much.",
                ),
                WEEK_PPC,
            ],
            id="negative float",
        ),
        pytest.param(lambda w: {"path_float_d": -0.004}, WEEK, id="float of a rounding"),
        pytest.param(
            lambda w: {"rewritten": pd.DataFrame({"task_code": ["M", "E", "M"]})},
            [
                WEEK_FINISH,
                ("Record", "Actual dates already reported were changed or removed (3): E, M. Keep the reason on file."),
                WEEK_PPC,
            ],
            id="actual date rewritten",
        ),
        pytest.param(lambda w: ppc_of_the_week(w, 80.0), [WEEK_FINISH], id="PPC 80"),
        pytest.param(
            lambda w: ppc_of_the_week(w, 79.9),
            [
                WEEK_FINISH,
                ("Commitments", "PPC is 79.9 %, under the 80 % target; 1 of the 1 periods read are below it."),
            ],
            id="PPC 79.9",
        ),
        pytest.param(lambda w: {"spi": 0.95}, WEEK, id="SPI 0.95"),
        pytest.param(
            lambda w: {"spi": 0.949},
            [*WEEK, ("Earned value", "SPI is 0.949: less work earned than planned to date.")],
            id="SPI 0.949",
        ),
        pytest.param(lambda w: {"quality": NEWLY_FAILING}, [*WEEK, QUALITY_ALERT], id="a criterion begins to fail"),
    ],
)
def test_the_alerts_of_a_week(week, change, expected):
    assert alerts(CONTENTS, replace(week, **change(week))) == expected


def test_a_date_missed_off_the_longest_path_is_one_float_alert_of_both_reports(week, month):
    """Twelve tasks miss an imposed date off the path: one alert, which counts 12 and names the first ten."""
    codes = [f"M{number:02d}" for number in range(12)]
    missed = pd.DataFrame({"task_code": codes, "task_name": codes, "total_float_d": -10.0})
    words = "12 open tasks off the longest path miss an imposed date: " + ", ".join(codes[:10]) + "."
    for contents, report in ((CONTENTS, week), (MONTH_CONTENTS, month)):
        before = alerts(contents, report)
        after = alerts(contents, replace(report, dates_missed=missed))
        assert [alert for alert in after if alert not in before] == [("Float", words)]
        assert len(after) == len(before) + 1


def last_float(month, float_d: float) -> dict:
    weeks = len(month.weeks)
    return weeks_with(month, "longest_path_float_d", *[0.0] * (weeks - 1), float_d)


@pytest.mark.parametrize(
    ("float_d", "value", "caption"),
    [
        (-0.1, "-0.1 wd", "negative: a date set is missed"),
        (-0.03, "-0.03 wd", "negative: a date set is missed"),
        (0.0, "0.0 wd", ""),
        (0.1, "0.1 wd", ""),
    ],
)
def test_a_date_is_said_missed_only_under_a_negative_float(week, month, float_d, value, caption):
    """docs/report.md: the alert's condition, a longest path with negative float, is the card's too."""
    weekly = sections.headline(replace(week, path_float_d=float_d))[1]
    monthly = month_sections.headline(replace(month, **last_float(month, float_d)))[1]
    assert weekly == monthly == ("Longest path float", value, caption)


def test_no_word_of_a_missed_date_without_a_float(week, month):
    none = last_float(month, float("nan"))
    assert sections.headline(replace(week, path_float_d=None))[1][2] == ""
    assert month_sections.headline(replace(month, **none))[1][2] == ""


@pytest.mark.parametrize(
    ("move", "words", "figure"),
    [
        (-0.005, "no move", "0 wd"),
        (-0.006, "0.01 working days lost", "-0.01 wd"),
        (0.049, "0.05 working days gained", "+0.05 wd"),
        (-0.05, "0.1 working days lost", "-0.1 wd"),
        (1.0, "1 working day gained", "+1.0 wd"),
    ],
)
def test_a_move_that_raises_an_alert_is_never_written_as_none(move, words, figure):
    """A move over 0.005 wd raises its alert (docs/report.md): its words take the decimals that show it."""
    assert (sections.in_words(move), sections.format_wd(move)) == (words, figure)


def test_a_table_cell_writes_a_move_that_counts():
    """The same 0.005 wd (docs/report.md): -0.04 is 0.04 working days lost, -0.005 is none."""
    cells = [html._cell(move, "shift_wd") for move in (-0.04, -0.005, 2.0)]
    assert cells == [f'<td class="figure">{figure}</td>' for figure in ("-0.04", "0", "+2.0")]


def test_nothing_is_said_kept_when_nothing_was_committed(week, month):
    """Ballard 2000, ch. 3: PPC divides by the commitments made; with none there is nothing kept or missed."""
    empty_week = replace(week, ppc=week.ppc.assign(committed=0, kept=0, ppc_week=None), missed=week.missed.iloc[:0])
    assert sections.CONTENTS["commitments"](empty_week).tables == ()
    empty_month = replace(month, ppc=month.ppc.assign(committed=0, kept=0), missed=month.missed.iloc[:0])
    keys = [table.key for table in MONTH_CONTENTS["commitments"](empty_month).tables]
    assert keys == ["report_month_ppc"]
