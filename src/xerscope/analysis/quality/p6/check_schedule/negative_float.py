"""P6-14, Negative Float."""

from __future__ import annotations

from ....schedule.populations import flagged_activities
from ...rules import RuleOutput, rule
from .population import open_activities_without_loe, without_float_note


@rule("p6_14_negative_float", "%")
def p6_14_negative_float(context) -> RuleOutput:
    """Tasks outside the float limit.

    Counts: flagged / checked
    Excludes: completed tasks, level of effort.
    Flagged when total float < 0 hours.

    46283: WBS summary, actual-finish and LOE removed
    """
    funnel = open_activities_without_loe(context)
    activities = funnel.rows

    flagged = activities[activities["total_float_hr_cnt"] < 0]
    return RuleOutput(
        flagged_activities(flagged),
        len(flagged),
        len(activities),
        note=without_float_note(activities),
        checked=activities,
        funnel=funnel,
    )
