"""What one check of a standard returns on one update."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import pandas as pd

from ...schedule.populations import Funnel
from ..standards import Metric

Status = Literal["pass", "fail", "info", "n/a", "error"]


@dataclass
class CheckResult:
    """The verdict of one check: its value, the counts it is made of, the rows behind them, the baseline."""

    metric: Metric
    status: Status
    value: float | None = None
    numerator: int | None = None
    denominator: int | None = None
    flagged: pd.DataFrame = field(default_factory=pd.DataFrame)
    note: str = ""
    checked: pd.DataFrame | None = None  # rows behind the denominator (RuleOutput.checked)
    counted: pd.DataFrame | None = None  # rows behind the numerator when they are not ``flagged``
    funnel: Funnel | None = None  # the named steps that cut ``checked`` from the file
    baseline: str = ""  # the baseline the result was computed on ("none" when it needs one and has none)
    against: str = ""  # the same, short: "name (Project ID) · kind" (``measured_against``), for the results table
    trace_task: str = ""  # RuleOutput.trace_task

    @property
    def note_with_baseline(self) -> str:
        """``note`` followed by the baseline, for the exports."""
        if not self.baseline:
            return self.note
        return f"{self.note} · baseline: {self.baseline}" if self.note else f"baseline: {self.baseline}"
