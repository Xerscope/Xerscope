"""P6-04, P6-05 and P6-06: the durations, lags and floats above the dialog's limit "x"."""

from __future__ import annotations

import operator

from ....schedule.populations import flagged_activities, flagged_relationships, lag_flagged
from ...rules import RuleOutput, rule
from .population import checked_links, external_links_note, open_activities_without_loe, without_float_note

# The "x" of P6-04, P6-05 and P6-06 in hours: 352 h, the value report R1 prints for the Check Schedule
# dialog (docs/standards.md, Sources). It is P6's own setting, not DCMA's 44 working days. p6.toml sets the
# value used; this is the default when a standard sets none (tests/test_rules.py ties the two).
LARGE_HOURS = 352


@rule("p6_04_large_durations", "%")
def p6_04_large_durations(context, limit_hours: float = LARGE_HOURS) -> RuleOutput:
    """Tasks outside the duration limit.

    Counts: flagged / checked
    Excludes: completed tasks, level of effort, milestones.

    101248: completed, WBS summary and LOE not included; milestones also out, as a P6 Professional
    r22.12 report shows (Ten Six) and EPPM's 46282 states
    """
    funnel = open_activities_without_loe(context).exclude("milestones", "46282")
    activities = funnel.rows
    remaining_hours = activities["remain_drtn_hr_cnt"]

    flagged = activities[remaining_hours > limit_hours]
    return RuleOutput(flagged_activities(flagged), len(flagged), len(activities), checked=activities, funnel=funnel)


@rule("p6_05_long_lags", "%", links=True)
def p6_05_long_lags(context, limit_hours: float = LARGE_HOURS) -> RuleOutput:
    """Relationships with the lag in question.

    Counts: flagged / checked
    Relationships counted: relationships where predecessor and successor are not both complete.

    46288: links between two actual-finished tasks removed
    """
    funnel = checked_links(context)
    relationships = funnel.rows

    flagged = lag_flagged(relationships, operator.gt, limit_hours)
    return RuleOutput(
        flagged_relationships(flagged),
        len(flagged),
        len(relationships),
        note=external_links_note(context, relationships),
        checked=relationships,
        funnel=funnel,
    )


@rule("p6_06_large_float", "%")
def p6_06_large_float(context, limit_hours: float = LARGE_HOURS) -> RuleOutput:
    """Tasks outside the float limit.

    Counts: flagged / checked
    Excludes: completed tasks, level of effort.

    46284: WBS summary, actual-finish and LOE removed
    """
    funnel = open_activities_without_loe(context)
    activities = funnel.rows

    flagged = activities[activities["total_float_hr_cnt"] > limit_hours]
    return RuleOutput(
        flagged_activities(flagged),
        len(flagged),
        len(activities),
        note=without_float_note(activities),
        checked=activities,
        funnel=funnel,
    )
