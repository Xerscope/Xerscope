"""P6-07, P6-08 and P6-09: relationship types, lags and negative lags."""

from __future__ import annotations

import operator

from ....schedule.populations import flagged_relationships, lag_flagged
from ...rules import RuleOutput, rule, share_of_type
from .population import checked_links, external_links_note


@rule("p6_07_relationship_types", "%", links=True)
def p6_07_relationship_types(context) -> RuleOutput:
    """Relationships of another type.

    Counts: of the required type / checked
    Relationships counted: relationships where predecessor and successor are not both complete.
    Counts relationships of type FS; the list shows the others.

    46287: actual = share of FS links in the subset
    """
    funnel = checked_links(context)
    finish_to_start = share_of_type(funnel.rows, "FS")
    remarks = (finish_to_start.note, external_links_note(context, funnel.rows))
    finish_to_start.note = "; ".join(remark for remark in remarks if remark)
    finish_to_start.funnel = funnel
    return finish_to_start


@rule("p6_08_lags", "%", links=True)
def p6_08_lags(context) -> RuleOutput:
    """Relationships with the lag in question.

    Counts: flagged / checked
    Relationships counted: relationships where predecessor and successor are not both complete.
    Flagged when lag > 0 hours.

    46289
    """
    return _lag_output(context, operator.gt)


@rule("p6_09_negative_lags", "%", links=True)
def p6_09_negative_lags(context) -> RuleOutput:
    """Relationships with the lag in question.

    Counts: flagged / checked
    Relationships counted: relationships where predecessor and successor are not both complete.
    Flagged when lag < 0 hours.

    46290: links between two actual-finished tasks removed
    """
    return _lag_output(context, operator.lt)


def _lag_output(context, compare) -> RuleOutput:
    """List the checked links whose lag in hours satisfies ``compare(lag, 0)``."""
    funnel = checked_links(context)
    relationships = funnel.rows

    flagged = lag_flagged(relationships, compare, 0)
    return RuleOutput(
        flagged_relationships(flagged),
        len(flagged),
        len(relationships),
        note=external_links_note(context, relationships),
        checked=relationships,
        funnel=funnel,
    )
