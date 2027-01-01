"""Sections of a report: the words, chart and tables of each kind, one function per kind.

Add a section: write its function here, add it to ``CONTENTS``, and give its kind a title in ``layout.TITLES``.
Every sentence is a rule applied to ``Figures``; no language model writes a word (ADR-0020).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go

from ..analysis.quality.checks import text_on_the_side_of
from ..analysis.schedule.baseline import KIND_NONE, KIND_TEXT
from ..store import update_labels
from ..viz.charts import INDEX_ALERT, PPC_TARGET, build_finish_trend, build_ppc
from .figures import Figures

SMALLEST_WD = 0.005  # a move under it is a rounding of the calendars, not a day

# what the weekly and the monthly report both cite
HALF_STEP_SOURCE = "half-stepped update analysis, AACE RP 29R-03 MIP 3.4"
TASK_CODE_SOURCE = "xerscope's reading of the half-step, docs/formulas.md §5.4"
TASK_CODE_CAUTION = "A value says who carries the task, not who answers for the delay."
PPC_SOURCE = "Last Planner System, percent plan complete"
MILESTONES_SOURCE = "milestone trend; working days of each milestone's own calendar, days lost negative"
STANDARDS_SOURCE = "P6 Check Schedule, DCMA 14-Point, DCMA DECM v8.0, xerscope integrity checks"


@dataclass(frozen=True)
class Table:
    """A table of a section: ``key`` names it on the page, ``empty`` replaces it when it has no row.

    ``change_names``: one per row when the planner gives the reason of each (``Layout.reasons``), else empty.
    """

    key: str
    frame: pd.DataFrame
    empty: str
    heading: str = ""
    change_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class Content:
    """What a section prints under its title, before the planner's text. ``source`` ends it."""

    paragraphs: tuple[str, ...] = ()
    chart: go.Figure | None = None
    tables: tuple[Table, ...] = ()
    source: str = ""


# --- words ----------------------------------------------------------------------------------------------


def format_date(value: object) -> str:
    """Return a date written out, or a dash."""
    return "–" if value is None or pd.isna(value) else f"{value:%d %b %Y}"


def format_wd(value: float | None) -> str:
    """Return a move in working days, signed; days lost are negative."""
    if value is None or pd.isna(value):
        return "–"
    if abs(value) <= SMALLEST_WD:
        return "0 wd"
    return f"{'+' if value > 0 else ''}{written_wd(value)} wd"


def written_wd(value: float) -> str:
    """Return working days with one decimal, or two so that a move that counts is not written as none."""
    return text_on_the_side_of(value, 1, lambda move: abs(move) <= SMALLEST_WD)


def in_words(value: float | None) -> str:
    """Return a move of the finish as a planner says it: "2 working days lost"."""
    if value is None or pd.isna(value):
        return "move not known"
    if abs(value) <= SMALLEST_WD:
        return "no move"
    days = f"{float(written_wd(abs(value))):g}"
    return f"{days} working day{'' if days == '1' else 's'} {'lost' if value < 0 else 'gained'}"


def format_percent(value: object) -> str:
    """Return a percentage without decimals, or a dash."""
    return "–" if value is None or pd.isna(value) else f"{value:.0f} %"


def format_ppc_beside_target(share: float | None) -> str:
    """Return a PPC written beside its target: no decimals, unless they would put it on the other side."""
    if share is None or pd.isna(share):
        return "–"
    return f"{text_on_the_side_of(share, 0, lambda ppc: ppc < PPC_TARGET)} %"


def format_index_beside_threshold(value: float) -> str:
    """Return an index written beside its alert: two decimals, or more so as not to read as on target."""
    return text_on_the_side_of(value, 2, lambda index: index < INDEX_ALERT)


def format_index(value: float | None) -> str:
    """Return an index such as SPI with two decimals, or a dash."""
    return "–" if value is None else f"{value:.2f}"


def why_no_spi(baseline_kind: str) -> str:
    """Return the words under an SPI card without a value: no baseline, or no PV at the status date."""
    return "no baseline" if baseline_kind == KIND_TEXT[KIND_NONE] else "no labor units planned to date"


def _ppc_words(figures: Figures) -> str:
    week = figures.ppc.iloc[-1]
    if not week["committed"]:
        return "Nothing was committed for this period, so there is no PPC."
    kept = f"{week['kept']} of {week['committed']} commitments were kept"
    return f"{kept} (PPC {format_ppc_beside_target(week['ppc_week'])}, target {PPC_TARGET} %)."


def summary_sentences(figures: Figures) -> list[str]:
    """Return the first lines of the report: the finish, what moved it, the commitments."""
    last = figures.updates.iloc[-1]
    finish = format_date(last["forecast_finish"])
    sentences = [
        f"The forecast finish is {finish}: {in_words(last['finish_shift_wd'])} since the previous update, "
        f"{in_words(figures.since_first_wd)} since the first one ({format_date(figures.first_date)})."
    ]
    if figures.read is not None:
        sentences.append(
            f"Progress accounts for {format_wd(figures.read.slip_wd)} and replanning for "
            f"{format_wd(figures.read.replanning_wd)}."
        )
    return [*sentences, _ppc_words(figures)]


def float_card(float_d: float | None) -> tuple[str, str, str]:
    """Return the card of the longest path's float; a date is said missed only under a negative float."""
    if float_d is None or pd.isna(float_d):
        return "Longest path float", "–", ""
    missed = "negative: a date set is missed" if float_d < -SMALLEST_WD else ""
    return "Longest path float", f"{written_wd(float_d)} wd", missed


def headline(figures: Figures) -> list[tuple[str, str, str]]:
    """Return the four figures under the summary: label, value, and what it was."""
    last, ppc = figures.updates.iloc[-1], figures.ppc["ppc_week"]
    float_d = figures.path_float_d
    return [
        ("Forecast finish", format_date(last["forecast_finish"]), format_wd(last["finish_shift_wd"]) + " this period"),
        float_card(float_d),
        ("PPC", format_percent(ppc.iloc[-1]), f"{format_percent(ppc.iloc[-2]) if len(ppc) > 1 else '–'} before"),
        (
            "SPI (labor units)",
            format_index(figures.spi),
            f"{format_index(figures.spi_before)} before"
            if figures.spi is not None
            else why_no_spi(figures.baseline_kind),
        ),
    ]


# --- alerts ---------------------------------------------------------------------------------------------


def _finish_alerts(figures: Figures) -> list[tuple[str, str]]:
    read, found = figures.read, []
    if read is None:
        return [("Reading", f"The updates cannot be recalculated: {figures.unread}.")]
    if read.slip_wd < -SMALLEST_WD:
        found.append(("Finish", f"Progress alone moved the finish: {in_words(read.slip_wd)}."))
        if read.replanning_wd > SMALLEST_WD:
            found.append(("Replanning", "Part of the slip was absorbed by replanning: check the new plan can be held."))
    if not read.is_finish_reproduced:
        found.append(("Reading", "The recalculated finish differs from P6's: read the shifts as indications."))
    if abs(read.residual_wd) > SMALLEST_WD:
        found.append(("Reading", f"{format_wd(read.residual_wd)} of the move are explained by no listed change."))
    if figures.by_code is not None and abs(figures.by_code.unattributed_wd) > SMALLEST_WD:
        found.append(("Reading", f"{format_wd(figures.by_code.unattributed_wd)} of the slip come from no task."))
    return found


def missed_date_alerts(missed: pd.DataFrame) -> list[tuple[str, str]]:
    """Return the alert on the imposed dates missed off the longest path (``dates_missed_off_path``), ten named."""
    if missed.empty:
        return []
    count = len(missed)
    words = "open task off the longest path misses" if count == 1 else "open tasks off the longest path miss"
    named = ", ".join(missed["task_code"].head(10))
    return [("Float", f"{count} {words} an imposed date: {named}.")]


def _record_alerts(figures: Figures) -> list[tuple[str, str]]:
    found = []
    if figures.path_float_d is not None and figures.path_float_d < -SMALLEST_WD:
        found.append(
            (
                "Float",
                f"The longest path has {written_wd(figures.path_float_d)} working days of float: a date set in the "
                "schedule is missed by that much.",
            )
        )
    found += missed_date_alerts(figures.dates_missed)
    if len(figures.rewritten):
        tasks = ", ".join(sorted(set(figures.rewritten["task_code"]))[:10])
        found.append(
            (
                "Record",
                f"Actual dates already reported were changed or removed ({len(figures.rewritten)}): {tasks}. "
                "Keep the reason on file.",
            )
        )
    return found


def performance_alerts(ppc_by_week: pd.Series, spi: float | None) -> list[tuple[str, str]]:
    """Return the last week's PPC and the SPI when under their thresholds: subject, sentence. Overview says the same."""
    found, ppc = [], ppc_by_week.dropna().astype(float)
    current = ppc_by_week.iloc[-1]
    if pd.notna(current) and current < PPC_TARGET:
        below = f"{int((ppc < PPC_TARGET).sum())} of the {len(ppc)} periods read are below it"
        found.append(
            ("Commitments", f"PPC is {format_ppc_beside_target(current)}, under the {PPC_TARGET} % target; {below}.")
        )
    if spi is not None and spi < INDEX_ALERT:
        found.append(
            ("Earned value", f"SPI is {format_index_beside_threshold(spi)}: less work earned than planned to date.")
        )
    return found


def quality_alerts(quality: pd.DataFrame) -> list[tuple[str, str]]:
    """Return the standards with a check that begins to fail: subject, sentence."""
    failing = quality[quality["newly_failing"] != ""]
    return [("Schedule quality", f"{row.standard}: now failing {row.newly_failing}.") for row in failing.itertuples()]


# --- one function per kind of section -------------------------------------------------------------------


def alerts_content(alerts: list[tuple[str, str]], period: str, other_threshold: str = "") -> Content:
    """Return the table of the alerts of a ``period`` ("period", "month") and the thresholds they crossed."""
    frame = pd.DataFrame(alerts, columns=["alert_subject", "alert_message"])
    return Content(
        tables=(Table("report_attention", frame, f"No figure crossed a threshold in this {period}."),),
        source=f"xerscope thresholds: PPC under {PPC_TARGET} %, SPI under {INDEX_ALERT}, {other_threshold}"
        "a check that begins to fail",
    )


def _attention(figures: Figures) -> Content:
    alerts = [
        *_finish_alerts(figures),
        *_record_alerts(figures),
        *performance_alerts(figures.ppc["ppc_week"], figures.spi),
        *quality_alerts(figures.quality),
    ]
    return alerts_content(alerts, "period")


def _finish(figures: Figures) -> Content:
    chart = build_finish_trend(figures.updates)
    if figures.read is None:
        return Content((f"What moved the finish cannot be read: {figures.unread}.",), chart)
    steps = figures.read.steps.iloc[1:]
    steps = steps[(steps["shift_wd"].abs() > SMALLEST_WD) | (steps["changes"] > 0)]
    table = Table("report_steps", steps[["step", "shift_wd", "changes"]], "Nothing changed the plan in this period.")
    return Content(chart=chart, tables=(table,), source=HALF_STEP_SOURCE)


def _code(figures: Figures) -> Content:
    by_code = figures.by_code
    if by_code is None:
        reason = figures.unread or "no task code was picked, or the previous update does not hold it"
        return Content((f"The slip is not read by task code: {reason}.",))
    split = (
        f"Read by {figures.code_type}. All together: {format_wd(by_code.together_wd)}. Overlap: "
        f"{format_wd(by_code.overlap_wd)}. Not attributed: {format_wd(by_code.unattributed_wd)}."
    )
    values = Table("report_code_values", by_code.values, "No task left the plan by itself in this period.")
    tasks = Table("report_code_tasks", by_code.tasks, "No task is off plan.", "Tasks off plan")
    return Content(
        (split, TASK_CODE_CAUTION),
        tables=(values,) if by_code.tasks.empty else (values, tasks),
        source=TASK_CODE_SOURCE,
    )


def _path(figures: Figures) -> Content:
    source = "longest path of each update, AACE RP 29R-03 3.4.E.9"
    if figures.path_unknown:
        return Content((figures.path_unknown,), source=source)
    counts = ", ".join(f"{name}: {count}" for name, count in figures.path_counts.items() if count)
    moves = figures.path_moves[["change", "task_code", "task_name", "finish"]]
    return Content(
        (f"Tasks on the longest path of either update, by what happened to them: {counts or 'none'}.",),
        tables=(Table("report_path", moves, "No task entered or left the longest path in this period."),),
        source=source,
    )


def _commitments(figures: Figures) -> Content:
    missed = figures.missed[["task_code", "task_name", "commitment", "planned_date"]]
    table = Table("report_missed", missed, "Every commitment was kept.", "Not kept")
    return Content(
        (_ppc_words(figures),),
        build_ppc(figures.ppc, labels=update_labels(figures.ppc["data_date"])),
        (table,) if figures.ppc.iloc[-1]["committed"] else (),
        PPC_SOURCE,
    )


def _ahead(figures: Figures) -> Content:
    return Content(
        tables=(Table("report_ahead", figures.ahead, "No start or finish is due in the next two weeks."),),
        source="starts and finishes still open, due within 14 calendar days of the status date, overdue ones included",
    )


def _milestones(figures: Figures) -> Content:
    columns = ["task_code", "task_name", "latest_forecast", "last_week_wd", "since_first_wd"]
    frame = figures.milestones.sort_values("latest_forecast")[columns]
    return Content(
        tables=(Table("report_milestones", frame, "No milestone is still open."),),
        source=MILESTONES_SOURCE,
    )


def _quality(figures: Figures) -> Content:
    return Content(
        tables=(Table("report_quality", figures.quality, "No standard was run."),),
        source=STANDARDS_SOURCE,
    )


def _changes(figures: Figures) -> Content:
    return Content(
        tables=(Table("report_changes", figures.change_totals, "Nothing changed between the two updates."),),
        source="changelog of the previous update against this one, docs/formulas.md §5",
    )


CONTENTS: dict[str, Callable[[Figures], Content]] = {
    "attention": _attention,
    "finish": _finish,
    "code": _code,
    "path": _path,
    "commitments": _commitments,
    "ahead": _ahead,
    "milestones": _milestones,
    "quality": _quality,
    "changes": _changes,
    "text": lambda figures: Content(),
}
