"""The tasks and links DCMA counts: PAM 200.1 section 4.0 leaves out what is complete, LOE or a milestone."""

from __future__ import annotations

from ....schedule.populations import Funnel, activity_funnel
from ...rules import link_funnel


def without_loe_and_milestones(funnel: Funnel) -> Funnel:
    """Take level of effort and milestones out: section 4.0 does not count them as tasks.

    A milestone is the P6 activity type here (docs/standards.md, "DCMA 14-Point (legacy)").
    """
    return funnel.exclude("loe", "PAM 200.1").exclude("milestones", "PAM 200.1")


def open_task_funnel(context) -> Funnel:
    """Return the DCMA population: the tasks not complete, without level of effort and milestones."""
    not_complete = activity_funnel(context.snapshot).exclude("complete", "PAM 200.1")
    return without_loe_and_milestones(not_complete)


def open_successor_link_funnel(context) -> Funnel:
    """Return the DCMA links: those whose successor is in the DCMA population (section 4.0)."""
    return link_funnel(context, "all", exclude=("complete", "loe", "milestones"), source="PAM 200.1")
