"""DECM 06A401a: the critical path test."""

from __future__ import annotations

from ...rules import RuleOutput, critical_path_output, rule

# Working days added to the first open critical task; xerscope's choice, the 06A401a sheet gives none.
SLIP_DAYS = 600


@rule("decm_06a401a_critical_path_test", "pass/fail")
def decm_06a401a_critical_path_test(context, slip_days: float = SLIP_DAYS) -> RuleOutput:
    """Add the slip (working days) to the first open critical task; the slip must reach the finish.

    06A401a asks whether the critical path is the longest path; its sheet (v8.0) tests that with a
    hard constraint earlier than the baseline date of the end point and compares the critical sets. This rule runs the
    slip test of DCMA-12 instead, read as DCMA-12 reads it: an approximation of 06A401a, not its method
    """
    return critical_path_output(context, slip_days)
