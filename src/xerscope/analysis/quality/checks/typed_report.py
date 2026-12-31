"""The counts typed from another tool's report (P6 Check Schedule summary), compared with ours.

Example: the report says P6-01 found 3 of 120 activities and we count 3 of 118. The line does not match:
``found`` agrees, ``total`` does not.
"""

from __future__ import annotations

import re

import pandas as pd

_COUNT = re.compile(r"\d{1,9}(\.0+)?")


def checked_counts(typed: pd.DataFrame) -> pd.DataFrame:
    """Return a report's ``id``, ``found``, ``total``, read as text, with whole numbers; a blank cell stays blank.

    Raises ValueError naming the check and the column of the first cell that is not a count.
    """
    counts = typed[["id", "found", "total"]].fillna("").apply(_stripped)
    for column in ("found", "total"):
        counts[column] = _whole_numbers(counts, column)
    return counts


def _stripped(cells: pd.Series) -> pd.Series:
    """Return the cells without the spaces around them."""
    return cells.str.strip()


def _whole_numbers(counts: pd.DataFrame, column: str) -> pd.Series:
    """Return a column of typed cells as whole numbers, blank where blank; raise on any other text."""
    cells = counts[column]
    wrong = counts[(cells != "") & ~cells.str.fullmatch(_COUNT)]
    if len(wrong):
        check, cell = wrong.iloc[0][["id", column]]
        raise ValueError(f"{check}, {column}: {cell[:40]!r} is not a whole number of zero or more")
    return pd.to_numeric(cells.where(cells != "")).astype("Int64")


def report_counts(got: pd.DataFrame, typed: pd.DataFrame | None = None) -> pd.DataFrame:
    """Return the lines of a report to fill, one per check of ``got`` (``results_frame``).

    ``found`` and ``total`` come from ``typed`` (a report's ``id``, ``found``, ``total``) where it names
    the check, blank elsewhere and when there is no report. A check ``typed`` names and ``got`` has not
    is left out.
    """
    checks = got[["id", "check"]]
    if typed is None:
        return checks.assign(found=pd.NA, total=pd.NA).astype({"found": "Int64", "total": "Int64"})
    return checks.merge(typed[["id", "found", "total"]], on="id", how="left")


def compare_counts(got: pd.DataFrame, expected: pd.DataFrame, keys: list[str] | None = None) -> pd.DataFrame:
    """Return found / total typed from a report beside those of ``results_frame``.

    ``expected`` has ``id``, ``found``, ``total`` (and ``file`` when ``keys`` names it). A line
    with neither count typed is not part of the report and is left out. ``match`` is False
    when either count differs or the check is not in ``got``.
    """
    keys = keys or ["id"]
    typed = expected.dropna(subset=["found", "total"], how="all")
    typed = typed.astype({"found": "Int64", "total": "Int64"})
    report_lines = typed[keys + ["found", "total"]]
    our_lines = got[keys + ["check", "found", "total"]]
    merged = report_lines.merge(our_lines, on=keys, how="left", suffixes=("_exp", ""))
    same = (merged["found_exp"] == merged["found"]) & (merged["total_exp"] == merged["total"])
    merged["match"] = same.fillna(False).astype(bool)
    return merged[keys + ["check", "found_exp", "found", "total_exp", "total", "match"]]


def mismatch_count(compared: pd.DataFrame) -> int:
    """Return how many lines of ``compare_counts`` differ from the report."""
    return int((~compared["match"]).sum())
