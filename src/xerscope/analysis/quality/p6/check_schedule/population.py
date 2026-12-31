"""The activities and links the P6 checks start from (101248), and the notes several of them write."""

from __future__ import annotations

import pandas as pd

from ....schedule.populations import Funnel, activity_funnel, not_judged_note, successors_elsewhere_note
from ...rules import link_funnel


def every_activity(context) -> Funnel:
    """Return every activity of the file; WBS summaries are never activities."""
    return activity_funnel(context.snapshot)


def open_activities(context) -> Funnel:
    """Return the activities not complete."""
    return every_activity(context).exclude("complete", "101248")


def open_activities_without_loe(context) -> Funnel:
    """Return the activities not complete, level of effort left out."""
    return open_activities(context).exclude("loe", "101248")


def checked_links(context) -> Funnel:
    """Return the relationships of the link checks: all but those between two complete activities."""
    return link_funnel(context, "not_both_complete", source="101248")


def without_float_note(activities: pd.DataFrame) -> str:
    """Count the activities with no total float (never scheduled, or blank in the export).

    Such an activity is neither above nor below a limit: it is not judged, and stays in the denominator.
    """
    return not_judged_note(activities["total_float_hr_cnt"].isna(), "total float")


def external_links_note(context, relationships: pd.DataFrame) -> str:
    """Say which links with other projects a relationship check holds and which it does not.

    A link from another project of the file is counted; one from a project not in the file is dropped; one to
    a successor in another project is not read. UNRESOLVED for P6 Professional (docs/standards.md, "P6 Check
    Schedule": the relationship checks).
    """
    counted = int(relationships["is_external"].astype(bool).sum())
    dropped = context.snapshot.external_links_dropped
    remarks = []
    if counted:
        remarks.append(f"{counted} link(s) from another project of the file: counted")
    if dropped:
        remarks.append(f"{dropped} link(s) from a project not in the file: not counted")
    if outbound := successors_elsewhere_note(context.snapshot.activities, "activity(ies)"):
        remarks.append(outbound)
    return "; ".join(remarks)
