"""DECM 06A212a: relationships whose successor progressed before the predecessor allowed it."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ....schedule.populations import Funnel, activity_funnel, flagged_relationships, successors_elsewhere_note
from ...rules import RuleOutput, rule

# The population step whose removed links the note counts.
_IN_PROJECT = "predecessor in the project"


@dataclass(frozen=True)
class _LinkDates:
    """Link by link, the dates of its two activities: actual when there is one, else forecast."""

    predecessor_start: pd.Series
    predecessor_finish: pd.Series
    successor_start: pd.Series
    successor_finish: pd.Series


@rule("decm_06a212a_out_of_sequence", "count", links=True)
def decm_06a212a_out_of_sequence(context) -> RuleOutput:
    """Progressed out of logic sequence.

    Counts: out of sequence /
    Relationships counted: relationships from an incomplete predecessor (the sheet's population;
        once the predecessor has finished, a successor that started before it is no longer out of
        sequence, as in P6's own check).
    Actual dates first, else forecast; lags are not added, so a lead that lets work overlap is also an
        out-of-sequence condition. A level of effort predecessor counts like any other.

    UNRESOLVED: v8.0 block 10 takes "all the finish-to-start relationships in the IMS containing an
    incomplete predecessor task/activity or milestone" and says nothing of LOE, so an LOE predecessor
    is kept; an LOE -> discrete link is also what 06A210a counts, and an LOE finishing with the work it
    spans puts its started successors out of sequence.

    06A212a: X = 0; FS (S.AS|S.FS) < P.FF, SS (S.AS|S.FS) < P.FS, FF (S.AF|S.FF) < P.FF, SF (S.AF|S.FF) <
    P.FS
    """
    tasks = context.snapshot.by_code
    open_tasks = activity_funnel(context.snapshot).exclude("complete", "DECM 8.0").rows
    funnel = _open_predecessor_links(context.snapshot, open_tasks)
    links = funnel.rows
    remarks = _link_remarks(context.snapshot, funnel, open_tasks)
    if links.empty:
        return RuleOutput(flagged_relationships(links), 0, 0, note=_joined(remarks), checked=links, funnel=funnel)
    dates = _link_dates(links, tasks)
    flagged = links[_is_out_of_sequence(links["type"], dates)]
    remarks = [_no_working_time_note(context.snapshot, flagged), *remarks]
    shown = _shown_links(flagged, tasks, dates)
    return RuleOutput(shown, len(flagged), len(links), note=_joined(remarks), checked=links, funnel=funnel)


def _open_predecessor_links(snapshot, open_tasks: pd.DataFrame) -> Funnel:
    """Return the sheet's relationships: into a task, from a predecessor of the project that is not complete."""
    tasks = snapshot.by_code
    funnel = Funnel(snapshot.relationships)
    funnel.keep("into a task", "model", lambda rows: rows["succ_code"].isin(tasks.index))
    funnel.keep(_IN_PROJECT, "model", lambda rows: ~rows["is_external"].astype(bool))
    funnel.keep("predecessor not complete", "DECM 8.0", lambda rows: rows["pred_code"].isin(open_tasks["task_code"]))
    return funnel


def _link_remarks(snapshot, funnel: Funnel, open_tasks: pd.DataFrame) -> list[str]:
    """Say which links with other projects the metric leaves out."""
    removed_by_step = {step.label: step.removed for step in funnel.steps}
    from_another_project = removed_by_step[_IN_PROJECT]
    left_out = len(from_another_project) + snapshot.external_links_dropped
    remarks = [successors_elsewhere_note(open_tasks, "incomplete task(s)")]
    if left_out:
        remarks.insert(0, f"{left_out} link(s) from a predecessor in another project: not counted")
    return remarks


def _joined(remarks: list[str]) -> str:
    """Join the remarks that say something into one note."""
    return "; ".join(remark for remark in remarks if remark)


def _link_dates(links: pd.DataFrame, tasks: pd.DataFrame) -> _LinkDates:
    """Look up the start and finish of both ends of each link (``tasks`` indexed by Activity ID)."""
    return _LinkDates(
        predecessor_start=links["pred_code"].map(tasks["start"]),
        predecessor_finish=links["pred_code"].map(tasks["finish"]),
        successor_start=links["succ_code"].map(tasks["start"]),
        successor_finish=links["succ_code"].map(tasks["finish"]),
    )


def _is_out_of_sequence(link_type: pd.Series, dates: _LinkDates) -> pd.Series:
    """Apply the sheet's test of each relationship type; lags are not added."""
    broken_fs = (link_type == "FS") & (dates.successor_start < dates.predecessor_finish)
    broken_ss = (link_type == "SS") & (dates.successor_start < dates.predecessor_start)
    broken_ff = (link_type == "FF") & (dates.successor_finish < dates.predecessor_finish)
    broken_sf = (link_type == "SF") & (dates.successor_finish < dates.predecessor_start)
    return broken_fs | broken_ss | broken_ff | broken_sf


def _no_working_time_note(snapshot, links: pd.DataFrame) -> str:
    """Count the flagged links whose two compared dates hold no working time on the predecessor's calendar.

    The sheet's formula reads the clock and names no calendar, so they are counted.
    """
    tasks = snapshot.by_code
    dates = _link_dates(links, tasks)
    # the successor's start in FS and SS, its finish otherwise; the predecessor's finish in FS and FF
    successor_date = dates.successor_start.where(links["type"].isin(("FS", "SS")), dates.successor_finish)
    predecessor_date = dates.predecessor_finish.where(links["type"].isin(("FS", "FF")), dates.predecessor_start)
    calendars = links["pred_code"].map(tasks["clndr_id"])
    count = int((snapshot.work_hours(calendars, successor_date, predecessor_date) == 0).sum())
    return f"{count} of them with no working time between the two dates on the predecessor's calendar" if count else ""


def _shown_links(flagged: pd.DataFrame, tasks: pd.DataFrame, dates: _LinkDates) -> pd.DataFrame:
    """Return the listed rows: each flagged link with its activity names and the four dates compared."""
    names = tasks["task_name"]
    named = flagged.assign(pred_name=flagged["pred_code"].map(names), succ_name=flagged["succ_code"].map(names))
    return flagged_relationships(named).assign(
        pred_start=dates.predecessor_start[flagged.index],
        pred_finish=dates.predecessor_finish[flagged.index],
        succ_start=dates.successor_start[flagged.index],
        succ_finish=dates.successor_finish[flagged.index],
    )
