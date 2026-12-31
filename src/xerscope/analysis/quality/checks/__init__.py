"""The checks of a standard run on an update: what each one found, pass or fail, and on how many items.

Worked example (the P6 standard, a file of 4 activities: A, B, C linked finish to start, D not linked, none
started). Check P6-01 "Logic" has the target "< 5%".

1. The rule of the check reads the file: activities without a predecessor or a successor, out of the
   activities checked. It finds 3 of the 4: A (no predecessor), C (no successor) and D (neither).
2. The value judged is the share, 3 / 4 = 75.0 %.
3. 75.0 % is not below 5 %: the status is "fail".

The other statuses: "pass"; "info" (no target, the value is for review); "n/a" (nothing to check, or the check
needs a baseline and there is none); "error" (the rule raised: its text is the note, and the other checks run).
The score of a standard is then the criteria in pass over those in pass or fail.

    standard = builtin_standards()["P6"]
    context = AnalysisContext(snapshot, baseline=Baseline.from_snapshot(baseline_snapshot))
    results_frame(run_standard(standard, context))

Read in this order:

1. ``result``: what one check returns.
2. ``running``: one check of a standard, then all of them.
3. ``score``: what a standard scores, and which results a page shows.
4. ``value_text``: the text of a value, never on the wrong side of its target.
5. ``tables``: the results as a table, one row per check.
6. ``item_lists``: the activities and relationships the checks list.
7. ``history``: every check on every update.
8. ``typed_report``: the counts of another tool's report, beside ours.

The rules themselves are in ``quality.rules`` and the folders of the standards.
"""

from ..rules import AnalysisContext
from .history import health_history, health_wide
from .item_lists import TRAIL_FRONT, flagged_codes, flagged_trail, with_baseline_note
from .result import CheckResult, Status
from .running import BASELINE_READERS, run_metric, run_standard, uses_baseline
from .score import StandardScore, shown_by_group, standard_score, status_counts
from .tables import results_frame, summary_frame
from .typed_report import checked_counts, compare_counts, mismatch_count, report_counts
from .value_text import fmt_value, text_on_the_side_of

__all__ = [
    "BASELINE_READERS",
    "TRAIL_FRONT",
    "AnalysisContext",
    "CheckResult",
    "StandardScore",
    "Status",
    "checked_counts",
    "compare_counts",
    "flagged_codes",
    "flagged_trail",
    "fmt_value",
    "health_history",
    "health_wide",
    "mismatch_count",
    "report_counts",
    "results_frame",
    "run_metric",
    "run_standard",
    "shown_by_group",
    "standard_score",
    "status_counts",
    "summary_frame",
    "text_on_the_side_of",
    "uses_baseline",
    "with_baseline_note",
]
