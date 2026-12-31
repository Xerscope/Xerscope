"""Sections of a monthly report: the words, chart and tables of each kind, one function per kind.

Add a section: as in ``sections.py``, with ``MONTH_CONTENTS`` here and ``layout.MONTH_TITLES``.
"""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from ..viz.charts import INDEX_ALERT, PPC_TARGET, build_scurve, build_slip_trend
from .month import DAYS_AHEAD, NEXT_TASKS, MonthFigures
from .sections import (
    SMALLEST_WD,
    Content,
    Table,
    float_card,
    format_date,
    format_index,
    format_index_beside_threshold,
    format_percent,
    format_ppc_beside_target,
    format_wd,
    in_words,
    missed_date_alerts,
    why_no_spi,
    written_wd,
)

LARGE_RAISE_D = 5  # a remaining duration raised by this many days in a week is an alert: a working week
LONGEST_GAP_D = 10  # calendar days between two updates past which a "week" hides what happened inside it


def _total(figures: MonthFigures, column: str) -> float | None:
    """Return the sum of the weeks, None when one of them could not be read."""
    total = figures.weeks[column].sum(skipna=False)
    return None if pd.isna(total) else float(total)


def _kept(figures: MonthFigures) -> tuple[int, int]:
    """Return the commitments kept and made over the weeks of the month."""
    return int(figures.ppc["kept"].sum()), int(figures.ppc["committed"].sum())


def _month_ppc(figures: MonthFigures) -> float | None:
    kept, committed = _kept(figures)
    return 100 * kept / committed if committed else None


def _ppc_words(figures: MonthFigures) -> str:
    kept, committed = _kept(figures)
    if not committed:
        return "Nothing was committed in this month, so there is no PPC."
    share = format_ppc_beside_target(_month_ppc(figures))
    return f"{kept} of the {committed} commitments of the month were kept (PPC {share}, target {PPC_TARGET} %)."


def summary_sentences(figures: MonthFigures) -> list[str]:
    """Return the first lines of the report: the finish, what moved it, the commitments."""
    sentences = [
        f"The forecast finish is {format_date(figures.finish)}: {in_words(figures.finish_shift_wd)} this month, "
        f"{in_words(figures.since_first_wd)} since the first update ({format_date(figures.first_date)})."
    ]
    slip, replanning = _total(figures, "slip_wd"), _total(figures, "replanning_wd")
    if slip is not None:
        sentences.append(f"Progress accounts for {format_wd(slip)} and replanning for {format_wd(replanning)}.")
    return [*sentences, _ppc_words(figures)]


def headline(figures: MonthFigures) -> list[tuple[str, str, str]]:
    """Return the four figures under the summary: label, value, and what it was."""
    kept, committed = _kept(figures)
    float_d = figures.weeks["longest_path_float_d"].iloc[-1]
    before, now = figures.spi
    return [
        ("Forecast finish", format_date(figures.finish), format_wd(figures.finish_shift_wd) + " this month"),
        float_card(float_d),
        ("PPC of the month", format_percent(_month_ppc(figures)), f"{kept} of {committed} commitments"),
        (
            "SPI (labor units)",
            format_index(now),
            why_no_spi(figures.baseline_kind) if now is None else f"{format_index(before)} before",
        ),
    ]


# --- alerts ---------------------------------------------------------------------------------------------


def _calendar_alert(figures: MonthFigures) -> list[str]:
    """Say that the weeks do not add up to the month: each is counted on the calendar of its own update."""
    weeks, month = _total(figures, "finish_shift_wd"), figures.finish_shift_wd
    if weeks is None or month is None or abs(weeks - month) <= SMALLEST_WD:
        return []
    return [
        f"The weeks add up to {format_wd(weeks)} and the month to {format_wd(month)}: the project calendar changed "
        "during the month. Each week is counted on its own update's calendar, the month on the last one's."
    ]


def _reading_alerts(figures: MonthFigures) -> list[tuple[str, str]]:
    """Say what makes the month hard to read: updates missing, weeks not recalculated, moves not explained."""
    found, weeks = [], figures.weeks
    dates = [figures.start_date, *weeks["data_date"]]
    for before, after in zip(dates, dates[1:], strict=False):
        if (days := (after - before).days) > LONGEST_GAP_D:
            found.append(
                f"{days} days without an update before {format_date(after)}: a change of plan can read as slow "
                "progress. Load the weekly updates."
            )
    unread = weeks[weeks["note"] != ""]
    found += [f"The week to {format_date(row.data_date)} is {row.note}." for row in unread.itertuples()]
    if (weeks["engine_gap_wd"].abs() > SMALLEST_WD).any():
        found.append("The recalculated finish of a week differs from P6's: read the shifts as indications.")
    found += _calendar_alert(figures)
    if weeks["residual_wd"].abs().sum() > SMALLEST_WD:
        found.append(f"{format_wd(weeks['residual_wd'].sum())} of the move are explained by no listed change.")
    if figures.unattributed_wd > SMALLEST_WD:
        found.append(f"{written_wd(figures.unattributed_wd)} wd of the slip come from no task.")
    return [("Reading", words) for words in found]


def _finish_alerts(figures: MonthFigures) -> list[tuple[str, str]]:
    found = []
    slip, replanning = _total(figures, "slip_wd"), _total(figures, "replanning_wd")
    if slip is not None and slip < -SMALLEST_WD:
        found.append(("Finish", f"Progress alone moved the finish: {in_words(slip)}."))
    if replanning is not None and replanning < -SMALLEST_WD:
        found.append(("Replanning", f"Changes to the plan moved the finish: {in_words(replanning)}."))
    if slip is not None and slip < -SMALLEST_WD and replanning is not None and replanning > SMALLEST_WD:
        found.append(("Replanning", "Part of the slip was absorbed by replanning: check the new plan can be held."))
    changes = figures.changes
    raised = changes[(changes["change"] == "remaining duration increased") & (changes["delta"] >= LARGE_RAISE_D)]
    for row in raised.itertuples():
        found.append(
            (
                "Replanning",
                f"{row.task_code} {row.task_name}: remaining duration raised from {row.before} to {row.after} days "
                f"in the week to {format_date(row.data_date)}.",
            )
        )
    return found


def _record_alerts(figures: MonthFigures) -> list[tuple[str, str]]:
    found = []
    float_d = figures.weeks["longest_path_float_d"].iloc[-1]
    if pd.notna(float_d) and float_d < -SMALLEST_WD:
        message = (
            f"The longest path has {written_wd(float_d)} working days of float: a date set in the schedule is missed."
        )
        found.append(("Float", message))
    found += missed_date_alerts(figures.dates_missed)
    if len(figures.rewritten):
        counts = figures.rewritten["task_code"].value_counts(sort=False)
        tasks = ", ".join(f"{code} ({count})" for code, count in counts.head(10).items())
        message = f"Actual dates already reported were changed or removed, by task: {tasks}. Keep the reason on file."
        found.append(("Record", message))
    if len(figures.late):
        message = f"{len(figures.late)} starts or finishes passed the latest date the plan of the month could bear."
        found.append(("Late dates", message))
    return found


def _performance_alerts(figures: MonthFigures) -> list[tuple[str, str]]:
    found, ppc = [], _month_ppc(figures)
    if ppc is not None and ppc < PPC_TARGET:
        found.append(("Commitments", _ppc_words(figures)))
    repeated = figures.missed[figures.missed["times_missed"] > 1]
    if len(repeated):
        tasks = ", ".join(f"{row.task_code} ({row.times_missed})" for row in repeated.head(10).itertuples())
        found.append(("Commitments", f"Missed more than once: {tasks}."))
    before, now = figures.spi
    if now is not None and now < INDEX_ALERT:
        opening = "" if before is None else f", {format_index(before)} at the start of the month"
        message = f"SPI is {format_index_beside_threshold(now)}{opening}: less work earned than planned."
        found.append(("Earned value", message))
    failing = figures.quality[figures.quality["newly_failing"] != ""]
    return found + [
        ("Schedule quality", f"{row.standard}: now failing {row.newly_failing}.") for row in failing.itertuples()
    ]


# --- one function per kind of section -------------------------------------------------------------------


def _attention(figures: MonthFigures) -> Content:
    alerts = [
        *_finish_alerts(figures),
        *_record_alerts(figures),
        *_performance_alerts(figures),
        *_reading_alerts(figures),
    ]
    frame = pd.DataFrame(alerts, columns=["alert_subject", "alert_message"])
    return Content(
        tables=(Table("report_attention", frame, "No figure crossed a threshold in this month."),),
        source=f"xerscope thresholds: PPC under {PPC_TARGET} %, SPI under {INDEX_ALERT}, a duration raised by "
        f"{LARGE_RAISE_D} days or more, a check that begins to fail",
    )


def _with_month(rows: pd.DataFrame, dates: pd.Series, month: dict) -> pd.DataFrame:
    """Return the weeks' rows named by their status date, then the month's own."""
    named = rows.assign(week_to=[format_date(date) for date in dates])
    return pd.concat([named, pd.DataFrame([{"week_to": "Month", **month}])], ignore_index=True)


def _finish(figures: MonthFigures) -> Content:
    moves = ["slip_wd", "replanning_wd", "finish_shift_wd"]
    month = {"finish": figures.finish, **{column: _total(figures, column) for column in moves}}
    rows = _with_month(figures.weeks[["finish", *moves]], figures.weeks["data_date"], month)
    table = Table("report_weeks", rows[["week_to", "finish", *moves]], "No week was read.")
    return Content(
        ("Slip: the plan was followed late. Replanning: the plan itself was changed.",),
        build_slip_trend(figures.charted),
        (table,),
        "half-stepped update analysis, AACE RP 29R-03 MIP 3.4, one reading per week",
    )


def _code(figures: MonthFigures) -> Content:
    if figures.by_code is None:
        return Content(("The slip is not read by task code: no task code was picked.",))
    return Content(
        (
            f"Read by {figures.code_type}: what the finish would have done each week had only that value left the "
            "plan. Weeks and values are not added up: two delays can move the finish once.",
            "A value says who carries the task, not who answers for the delay.",
        ),
        tables=(Table("report_code_weeks", figures.by_code, "No task left the plan by itself in this month."),),
        source="xerscope's reading of the half-step, docs/formulas.md §5.4",
    )


def _milestones(figures: MonthFigures) -> Content:
    return Content(
        tables=(Table("report_month_milestones", figures.milestones, "No milestone is still open."),),
        source="milestone trend; working days of each milestone's own calendar, days lost negative",
    )


def _progress(figures: MonthFigures) -> Content:
    if figures.progress is None:
        return Content(("There is no baseline, so there is no earned value to show.",))
    rows = figures.progress[figures.progress["data_date"] >= figures.start_date]
    table = Table("report_progress", rows[["data_date", "pv_hr", "ev_hr", "spi"]].reset_index(drop=True), "No update.")
    chart = build_scurve(figures.planned_curve, figures.progress, figures.forecast, figures.data_date, percent=True)
    return Content(chart=chart, tables=(table,), source="earned value in labor units")


def _commitments(figures: MonthFigures) -> Content:
    weeks = figures.ppc
    counts = [f"{row.kept} of {row.committed}" for row in weeks.itertuples()]
    kept, committed = _kept(figures)
    month = {"kept_of": f"{kept} of {committed}", "ppc_week": _month_ppc(figures)}
    rows = _with_month(weeks[["ppc_week"]].assign(kept_of=counts), weeks["data_date"], month)
    rows["ppc_week"] = rows["ppc_week"].astype(float)
    by_week = Table("report_month_ppc", rows[["week_to", "kept_of", "ppc_week"]], "No week was read.")
    missed = Table("report_month_missed", figures.missed, "Every commitment was kept.", "Not kept")
    return Content(
        (_ppc_words(figures),),
        tables=(by_week, missed) if committed else (by_week,),
        source="Last Planner System, percent plan complete; the month counts every weekly commitment",
    )


def _late(figures: MonthFigures) -> Content:
    return Content(
        ("Starts and finishes that could not pass the status date without delaying a set date, and did.",),
        tables=(Table("report_late", figures.late, "None: every task that is late still had float."),),
        source="late dates P6 stored in the update that opens the month",
    )


def _path(figures: MonthFigures) -> Content:
    moves = figures.path_moves[["change", "task_code", "task_name", "finish"]]
    changed = Table("report_path", moves, "The same tasks drive the finish as at the start.", "Changes in the month")
    nothing_open = figures.path_unknown or "No open task is on it."
    return Content(
        (figures.path_unknown,) if figures.path_unknown else (),
        tables=(
            *(() if figures.path_unknown else (changed,)),
            Table("report_path_open", figures.path, nothing_open, "Open tasks on the longest path"),
            Table("report_next_float", figures.next_float, "No other task is open.", "Next lowest float"),
        ),
        source=f"longest path of the last update; next lowest float: the {NEXT_TASKS} open tasks outside it with the "
        "least total float",
    )


def _changes(figures: MonthFigures) -> Content:
    changes = figures.changes
    named = changes["field"].where(changes["category"].isin(["Relationships", "Resources", "Options"]), "")
    what = changes["change"] + named.map(lambda field: f" ({field})" if field else "")
    rows = changes[["data_date", "task_code", "task_name"]].assign(
        change=what, before=changes["before"], after=changes["after"]
    )
    table = Table("report_reasons", rows, "The plan was not changed.", change_names=tuple(changes["name"]))
    return Content(
        tables=(table,),
        source="changelog of each week, docs/formulas.md §5; dates and floats moved by the calculation are left out",
    )


def _ahead(figures: MonthFigures) -> Content:
    return Content(
        tables=(Table("report_month_ahead", figures.ahead, "No start or finish is due in the next month."),),
        source=f"starts and finishes still open, due within {DAYS_AHEAD} calendar days of the status date, overdue "
        "ones included",
    )


def _quality(figures: MonthFigures) -> Content:
    return Content(
        tables=(Table("report_quality", figures.quality, "No standard was run."),),
        source="P6 Check Schedule, DCMA 14-Point, DCMA DECM v8.0, xerscope integrity checks; end of the month "
        "against its start; out-of-sequence work is INT-02",
    )


MONTH_CONTENTS: dict[str, Callable[[MonthFigures], Content]] = {
    "attention": _attention,
    "finish": _finish,
    "code": _code,
    "milestones": _milestones,
    "progress": _progress,
    "commitments": _commitments,
    "late": _late,
    "path": _path,
    "changes": _changes,
    "ahead": _ahead,
    "quality": _quality,
    "text": lambda figures: Content(),
}
