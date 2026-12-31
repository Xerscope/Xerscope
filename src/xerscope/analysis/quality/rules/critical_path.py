"""The critical path test as a rule: delay a critical task and see whether the project finish moves."""

from __future__ import annotations

import pandas as pd

from ...schedule.cpm import critical_path_test
from ...schedule.populations import finish_driver
from .registry import AnalysisContext, RuleOutput


def critical_path_output(context: AnalysisContext, slip_days: float) -> RuleOutput:
    """Value 1 when the finish follows a slip of ``slip_days`` on the first open critical task, else 0.

    No value, with the reason in the note, when the test has nothing to run on.
    """
    if context.snapshot.data_date is None:
        return RuleOutput(note="no status date")
    if finish_driver(context.snapshot) is None:
        return RuleOutput(note="no remaining work")
    if not _has_task_to_delay(context.snapshot.activities):
        return RuleOutput(note="no open task to delay")
    test = critical_path_test(context.snapshot, slip_days)
    value = 1.0 if test.passed else 0.0
    return RuleOutput(value=value, note=test.note, flagged=pd.DataFrame(test.blocking), trace_task=test.held_task)


def _has_task_to_delay(activities: pd.DataFrame) -> bool:
    """Tell whether an open activity can be lengthened: neither a milestone nor a level of effort."""
    cannot_be_delayed = activities["is_complete"] | activities["is_loe"] | activities["is_milestone"]
    return bool((~cannot_be_delayed).any())
