"""What a standard scores: its criteria in pass over its criteria evaluated, and the results a page shows.

A criterion is one metric, or the metrics sharing an ``item``. Example: M1 passes, M2a passes, M2b fails
(item "M2"), M3 is for review only. The score is 1 of 2 = 50 %, the failed criterion "M2 (M2b)".
"""

from __future__ import annotations

from dataclasses import dataclass

from .result import CheckResult

Criteria = dict[tuple[bool, str], list[CheckResult]]  # (is an item, item or metric id) -> its results


@dataclass(frozen=True)
class StandardScore:
    """Criteria in pass over criteria evaluated (pass + fail); info, n/a and error are not evaluated.

    A criterion is a metric, or the metrics sharing an ``item`` (one line of the source written as
    several metrics): it fails when one of them fails.
    """

    passed: int
    evaluated: int
    failed_ids: tuple[str, ...]

    @property
    def share(self) -> float | None:
        """Passed over evaluated, None when no check was evaluated (the score is n/a)."""
        return self.passed / self.evaluated if self.evaluated else None

    @property
    def value(self) -> str:
        """The share as the card writes it, "–" without one."""
        return "–" if self.share is None else f"{100 * self.share:.0f} %"

    @property
    def detail(self) -> str:
        """The line under the share: how many criteria were evaluated and which failed."""
        if not self.evaluated:
            return "0 evaluated"
        failed = f": {', '.join(self.failed_ids)}" if self.failed_ids else ""
        return f"{self.evaluated} evaluated · {len(self.failed_ids)} fail{failed}"


def standard_score(results: list[CheckResult]) -> StandardScore:
    """Return the score of one standard from its results (xerscope convention, docs/formulas.md §1.6)."""
    criteria = _results_by_criterion(results)
    failed = tuple(
        _failed_label(label, members) for (_, label), members in criteria.items() if _has_status(members, "fail")
    )
    passed = sum(_is_passed(members) for members in criteria.values())
    return StandardScore(passed, passed + len(failed), failed)


def _results_by_criterion(results: list[CheckResult]) -> Criteria:
    """Return the results grouped by criterion, in the order met: the metric's ``item``, else its id.

    The key tells the two apart: an item named like another metric's id is not that metric's criterion.
    """
    criteria: Criteria = {}
    for result in results:
        item = result.metric.item
        criteria.setdefault((bool(item), item or result.metric.id), []).append(result)
    return criteria


def _has_status(members: list[CheckResult], status: str) -> bool:
    """Return whether one result of a criterion has this status."""
    return any(result.status == status for result in members)


def _is_passed(members: list[CheckResult]) -> bool:
    """Return whether a criterion passes: one of its metrics passes and none fails."""
    return not _has_status(members, "fail") and _has_status(members, "pass")


def _failed_label(label: str, members: list[CheckResult]) -> str:
    """Return the failed criterion as the card names it: an item names the metrics that failed it."""
    if not members[0].metric.item:
        return label
    return f"{label} ({', '.join(result.metric.id for result in members if result.status == 'fail')})"


def status_counts(results: list[CheckResult]) -> dict[str, int]:
    """Return how many results have each status (0 when none), and ``scored``.

    ``scored`` counts those with a target: pass + fail.
    """
    counts = dict.fromkeys(("pass", "fail", "info", "n/a", "error"), 0)
    for result in results:
        counts[result.status] += 1
    counts["scored"] = counts["pass"] + counts["fail"]
    return counts


def shown_by_group(results: list[CheckResult], only_failed: bool = False) -> dict[str, list[CheckResult]]:
    """Return the results to show (all, or the failed ones), by group.

    The groups come in order of first appearance, each check in the order of ``results`` within its
    group (a standard may interleave its groups).
    """
    groups: dict[str, list[CheckResult]] = {}
    for result in results:
        if not only_failed or result.status == "fail":
            groups.setdefault(result.metric.group, []).append(result)
    return groups
