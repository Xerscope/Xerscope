"""A population built one named filter at a time, each with the text it follows and the rows it removed.

funnel = activity_funnel(context.snapshot).exclude("complete", "101248")
funnel.rows   # the population
funnel.steps  # [Step("not complete", "101248", <the rows removed>, 790)]
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd

from ....xer import Snapshot
from .exclusions import EXCLUSIONS, as_flag

# The texts a population step follows, by the token a step cites (docs/standards.md, Sources).
STEP_SOURCES = {
    "101248": "https://docs.oracle.com/cd/G18296_01/client_help/en_US/101248.htm",
    "46278": "https://docs.oracle.com/cd/G18294_01/p6help/en/46278.htm",
    "46282": "https://docs.oracle.com/cd/G18294_01/p6help/en/46282.htm",
    "Ten Six": "https://tensix.com/using-the-p6-check-schedule-tool/",
    "R1": "docs/standards.md: P6 Professional Check Schedule report R1",
    "model": (
        "docs/formulas.md 1.1: a relationship counts when its successor is a task of the file"
        " (the predecessor may be a task of another project of the file)"
    ),
    "PAM 200.1": "https://mail.mosaicprojects.com.au/PDF-Gen/DCMA-PAM-200-1.pdf",
    "DECM 8.0": "https://ssitools.com/helpandsuport/DECM/help/ssi_decm_schedule_tests.htm",
    "AACE 29R-03": "docs/standards.md: AACE RP 29R-03, Forensic Schedule Analysis (rev. April 25, 2011)",
    "xerscope": "docs/standards.md: INTEGRITY and the exclusions your own standard sets (not a published standard)",
    "ask": "analysis/query.py: a filter the Gantt Ask field understood from the sentence, as the page's widgets",
}


@dataclass
class Step:
    """One filter of a funnel, as it was applied."""

    label: str  # what the step keeps, e.g. "not complete"
    source: str  # a key of STEP_SOURCES
    removed: pd.DataFrame  # the rows this step took out
    left: int  # rows kept after it


@dataclass
class Funnel:
    """A population and the steps that led to it, so that a reviewer sees what each one removed."""

    rows: pd.DataFrame  # the population so far
    data_date: pd.Timestamp | None = None
    start: int = 0  # rows before the first step
    steps: list[Step] = field(default_factory=list)

    def __post_init__(self) -> None:
        """Count the rows the funnel starts from."""
        self.start = len(self.rows)

    def keep(self, label: str, source: str, predicate: Callable[[pd.DataFrame], pd.Series]) -> Funnel:
        """Keep the rows ``predicate`` is True for, and record the step. Return the funnel itself."""
        if source not in STEP_SOURCES:
            raise ValueError(f"step {label!r}: unknown source {source!r}")
        is_kept = as_flag(predicate(self.rows))
        self.steps.append(Step(label, source, self.rows[~is_kept], int(is_kept.sum())))
        self.rows = self.rows[is_kept]
        return self

    def exclude(self, key: str, source: str) -> Funnel:
        """Leave out what ``EXCLUSIONS`` removes under ``key``, as one step."""
        exclusion = EXCLUSIONS[key]

        def is_not_excluded(rows: pd.DataFrame) -> pd.Series:
            return ~as_flag(exclusion.removes(rows, self.data_date))

        return self.keep(exclusion.label, source, is_not_excluded)


def activity_funnel(snapshot: Snapshot) -> Funnel:
    """Start a funnel from every activity of the file (WBS summaries are never activities)."""
    return Funnel(snapshot.activities, snapshot.data_date)
