"""The results of a standard as a table, one row per check: the numbers and the text shown for them."""

from __future__ import annotations

import pandas as pd

from .result import CheckResult
from .value_text import fmt_value

RESULT_COLUMNS = [
    "id",
    "group",
    "check",
    "description",
    "target",
    "result",
    "count",
    "actual",
    "found",
    "total",
    "status",
    "note",
]


def results_frame(results: list[CheckResult]) -> pd.DataFrame:
    """Return one row per result: its numbers and the text shown for them.

    The numbers are ``actual``, ``found``, ``total``; the text ``target``, ``result``, ``count``.
    """
    frame = pd.DataFrame([_result_row(result) for result in results], columns=RESULT_COLUMNS)
    frame[["found", "total"]] = frame[["found", "total"]].astype("Int64")
    return frame


def _result_row(result: CheckResult) -> dict:
    """Return the row of one check in ``results_frame``."""
    return {
        "id": result.metric.id,
        "group": result.metric.group,
        "check": result.metric.name,
        "description": result.metric.description,
        "target": result.metric.threshold_label,
        "result": _result_text(result),
        "count": _count_text(result),
        "actual": result.value,
        "found": result.numerator,
        "total": result.denominator,
        "status": result.status,
        "note": result.note,
    }


def _result_text(result: CheckResult) -> str:
    """Return the value as written in the table, "–" for a check that gave none."""
    if result.status in ("n/a", "error"):
        return "–"
    return fmt_value(result.value, result.metric.unit, result.metric)


def _count_text(result: CheckResult) -> str:
    """Return "found / total", the number found alone, or "" for a check that counts nothing."""
    if result.numerator is not None and result.denominator is not None:
        return f"{result.numerator} / {result.denominator}"
    return "" if result.numerator is None else str(result.numerator)


def summary_frame(results: list[CheckResult]) -> pd.DataFrame:
    """Return ``results_frame`` for the summary and its export.

    It adds ``flagged``, the number of items each check lists, and ``baseline``, the short name of the
    baseline the result was computed on ("" for a check that reads none); ``note`` names it in full.
    """
    flagged_count = [len(result.flagged) for result in results]
    short_baseline = [result.against for result in results]
    summary = results_frame(results).assign(flagged=flagged_count, baseline=short_baseline)
    summary["note"] = [result.note_with_baseline for result in results]
    return summary
